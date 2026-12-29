"""Prepare the vision models. No PyTorch needed.

  1. download the official weights from their GitHub releases and check their SHA-256
  2. rebuild OpenCLIP ViT-B/16 as two ONNX graphs, one for photos and one for text, with the big
     matrices stored in 8 bits. That makes the files four times smaller and faster on a CPU.

Usage:  python tools/build_models.py [output folder]
"""
from __future__ import annotations

import collections
import hashlib
import pickle
import struct
import sys
import urllib.request
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

RECIPE = "1"  # one higher when the two encoders have to be built in another way
OPENCLIP = "https://github.com/mlfoundations/open_clip/releases/download/v0.2-weights/vit_b_16-laion400m_e32-55e67d44.pt"
U2NETP = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx"
DISK = "https://github.com/fabio-sim/LightGlue-ONNX/releases/download/v1.0.0/disk.onnx"
LIGHTGLUE = "https://github.com/fabio-sim/LightGlue-ONNX/releases/download/v1.0.0/disk_lightglue_fused_cpu.onnx"
BPE = "https://raw.githubusercontent.com/openai/CLIP/main/clip/bpe_simple_vocab_16e6.txt.gz"
SHA = {
    OPENCLIP: "55e67d44b44d9e39aaf299a5c616aaf10a655879d6bd5854027b4a254aa2e7d5",
    U2NETP: "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8",
    DISK: "f02f18e254bd52d978981c715a4e7961f15afaa23290379b9b357f6745df12c4",
    LIGHTGLUE: "2528772049c4d745102a389cb87ad0326d30bb3f4dbdf6520fee4fa04786e029",
    BPE: "924691ac288e54409236115652ad4aa250f48203de50a9e4722a6ecd48d6804a",
}


def fetch(url: str, to: Path) -> Path:
    if not (to.exists() and sha256(to) == SHA[url]):
        print(f"downloading {url.rsplit('/', 1)[1]}", flush=True)
        part = to.with_suffix(".part")
        with urllib.request.urlopen(url) as src, open(part, "wb") as dst:
            while block := src.read(1 << 20):
                dst.write(block)
        if sha256(part) != SHA[url]:
            part.unlink()
            raise SystemExit(f"{url} does not match its known checksum, so it was not used")
        part.replace(to)
    return to


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


# --- reading a PyTorch checkpoint without PyTorch -----------------------------------------------

DTYPES = {"FloatStorage": np.float32, "HalfStorage": np.float16, "LongStorage": np.int64, "BoolStorage": np.bool_}


class TensorsOnly(pickle.Unpickler):
    """A pickle can run code while it loads. This reader refuses everything except plain tensors."""

    def __init__(self, f):
        super().__init__(f)
        self.storages: dict[str, dict] = {}

    def find_class(self, module, name):
        if (module, name) == ("collections", "OrderedDict"):
            return collections.OrderedDict
        if (module, name) == ("torch._utils", "_rebuild_tensor_v2"):
            return lambda storage, offset, size, stride, *_: (storage, offset, size, stride)
        if module == "torch" and name in DTYPES:
            return name
        raise pickle.UnpicklingError(f"refused to load {module}.{name}")

    def persistent_load(self, pid):
        _, kind, key, _, count, _ = pid
        return self.storages.setdefault(key, {"dtype": DTYPES[kind], "count": count})


def read_checkpoint(path: Path) -> dict[str, np.ndarray]:
    with open(path, "rb") as f:
        assert pickle.load(f) == 0x1950A86A20F9469CFC6C, "not a PyTorch checkpoint"
        pickle.load(f), pickle.load(f)  # protocol version and platform
        reader = TensorsOnly(f)
        tree = reader.load()
        for key in pickle.load(f):
            storage = reader.storages[key]
            (count,) = struct.unpack("<q", f.read(8))
            storage["data"] = np.memmap(path, storage["dtype"], "r", f.tell(), (count,))
            f.seek(storage["data"].nbytes, 1)
    out = {}
    for name, (storage, offset, size, stride) in tree.get("state_dict", tree).items():
        item = storage["data"].itemsize
        view = np.lib.stride_tricks.as_strided(storage["data"][offset:], size, [s * item for s in stride])
        out[name.removeprefix("module.")] = np.ascontiguousarray(view)
    return out


# --- rebuilding the two halves of CLIP as ONNX ---------------------------------------------------


class Graph:
    def __init__(self):
        self.nodes, self.weights, self.n = [], [], 0

    def const(self, value, dtype=np.float32) -> str:
        self.n += 1
        self.weights.append(numpy_helper.from_array(np.asarray(value, dtype), f"w{self.n}"))
        return f"w{self.n}"

    def op(self, kind, *inputs, outputs=1, **attrs):
        self.n += 1
        names = [f"t{self.n}"] + [f"t{self.n}_{i}" for i in range(1, outputs)]
        self.nodes.append(helper.make_node(kind, list(inputs), names, **attrs))
        return names[0] if outputs == 1 else names

    def linear(self, x, weight, bias):
        """x @ weight + bias, with the weights rounded to 8 bits and one scale per output."""
        scale = np.abs(weight).max(axis=1) / 127
        small = np.rint(weight / scale[:, None]).T
        x8, x_scale, x_zero = self.op("DynamicQuantizeLinear", x, outputs=3)
        y = self.op("Cast", self.op("MatMulInteger", x8, self.const(small, np.int8), x_zero), to=TensorProto.FLOAT)
        return self.op("Add", self.op("Mul", y, self.op("Mul", x_scale, self.const(scale))), self.const(bias))

    def lookup(self, table, index):
        scale = np.abs(table).max(axis=1, keepdims=True) / 127
        small = self.op("Gather", self.const(np.rint(table / scale), np.int8), index, axis=0)
        return self.op("Mul", self.op("Cast", small, to=TensorProto.FLOAT), self.op("Gather", self.const(scale), index, axis=0))

    def norm(self, x, sd, name):
        return self.op("LayerNormalization", x, self.const(sd[name + ".weight"]), self.const(sd[name + ".bias"]), axis=-1, epsilon=1e-5)

    def transformer(self, x, sd, prefix, layers, width, heads, mask=None):
        split = self.const([0, 0, heads, width // heads], np.int64)
        join = self.const([0, 0, width], np.int64)
        scale = self.const((width // heads) ** -0.5)
        for i in range(layers):
            p = f"{prefix}resblocks.{i}."
            y = self.norm(x, sd, p + "ln_1")
            w, b = np.split(sd[p + "attn.in_proj_weight"], 3), np.split(sd[p + "attn.in_proj_bias"], 3)
            q, k, v = (self.op("Reshape", self.linear(y, w[j], b[j]), split) for j in range(3))
            q = self.op("Transpose", q, perm=[0, 2, 1, 3])
            k = self.op("Transpose", k, perm=[0, 2, 3, 1])
            v = self.op("Transpose", v, perm=[0, 2, 1, 3])
            a = self.op("Mul", self.op("MatMul", q, k), scale)
            if mask is not None:
                a = self.op("Add", a, mask)
            y = self.op("MatMul", self.op("Softmax", a, axis=-1), v)
            y = self.op("Reshape", self.op("Transpose", y, perm=[0, 2, 1, 3]), join)
            x = self.op("Add", x, self.linear(y, sd[p + "attn.out_proj.weight"], sd[p + "attn.out_proj.bias"]))
            y = self.norm(x, sd, p + "ln_2")
            y = self.op("Gelu", self.linear(y, sd[p + "mlp.c_fc.weight"], sd[p + "mlp.c_fc.bias"]))
            x = self.op("Add", x, self.linear(y, sd[p + "mlp.c_proj.weight"], sd[p + "mlp.c_proj.bias"]))
        return x

    def unit(self, x):
        length = self.op("ReduceL2", x, self.const([-1], np.int64), keepdims=1)
        return self.op("Div", x, length)

    def model(self, name, inp, out) -> onnx.ModelProto:
        self.nodes[-1].output[0] = out.name
        graph = helper.make_graph(self.nodes, name, [inp], [out], self.weights)
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 20)], producer_name="sherlost")
        model.ir_version = 10
        onnx.checker.check_model(model)
        return model


def photo_encoder(sd) -> onnx.ModelProto:
    g = Graph()
    x = g.op("Conv", "photo", g.const(sd["visual.conv1.weight"]), kernel_shape=[16, 16], strides=[16, 16])
    x = g.op("Transpose", g.op("Reshape", x, g.const([0, 768, 196], np.int64)), perm=[0, 2, 1])
    batch = g.op("Shape", x, start=0, end=1)
    token = g.op("Expand", g.const(sd["visual.class_embedding"].reshape(1, 1, -1)), g.op("Concat", batch, g.const([1, 768], np.int64), axis=0))
    x = g.op("Add", g.op("Concat", token, x, axis=1), g.const(sd["visual.positional_embedding"]))
    x = g.transformer(g.norm(x, sd, "visual.ln_pre"), sd, "visual.transformer.", 12, 768, 12)
    x = g.op("Gather", x, g.const(0, np.int64), axis=1)
    g.unit(g.op("MatMul", g.norm(x, sd, "visual.ln_post"), g.const(sd["visual.proj"])))
    return g.model(
        "photo",
        helper.make_tensor_value_info("photo", TensorProto.FLOAT, ["n", 3, 224, 224]),
        helper.make_tensor_value_info("vector", TensorProto.FLOAT, ["n", 512]),
    )


def text_encoder(sd) -> onnx.ModelProto:
    g = Graph()
    x = g.op("Add", g.lookup(sd["token_embedding.weight"], "tokens"), g.const(sd["positional_embedding"]))
    causal = np.triu(np.full((77, 77), -1e4, np.float32), 1)
    x = g.transformer(x, sd, "transformer.", 12, 512, 8, g.const(causal))
    end = g.op("ArgMax", "tokens", axis=1, keepdims=1)
    end = g.op("Expand", g.op("Unsqueeze", end, g.const([2], np.int64)), g.op("Concat", g.op("Shape", end, start=0, end=1), g.const([1, 512], np.int64), axis=0))
    x = g.op("Squeeze", g.op("GatherElements", g.norm(x, sd, "ln_final"), end, axis=1), g.const([1], np.int64))
    g.unit(g.op("MatMul", x, g.const(sd["text_projection"])))
    return g.model(
        "text",
        helper.make_tensor_value_info("tokens", TensorProto.INT64, ["n", 77]),
        helper.make_tensor_value_info("vector", TensorProto.FLOAT, ["n", 512]),
    )


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    fetch(U2NETP, out / "cutout.onnx")  # finds the object
    fetch(DISK, out / "details.onnx")  # finds small details on it
    fetch(LIGHTGLUE, out / "pairs.onnx")  # pairs the details of two photos
    fetch(BPE, out / "bpe.txt.gz")
    recipe = out / "recipe.txt"
    made_with = recipe.read_text() if recipe.exists() else "1"  # the first ones had no note yet
    if (out / "photo.onnx").exists() and (out / "text.onnx").exists() and made_with == RECIPE:
        print("models are ready")
        return
    sd = read_checkpoint(fetch(OPENCLIP, out / "openclip.pt"))
    for name, build in (("photo", photo_encoder), ("text", text_encoder)):
        onnx.save(build(sd), out / f"{name}.onnx")
        print(f"{name}.onnx  {(out / f'{name}.onnx').stat().st_size / 1e6:.0f} MB", flush=True)
    (out / "openclip.pt").unlink()
    recipe.write_text(RECIPE)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "models"))
