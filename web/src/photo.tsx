import { CameraIcon, XIcon } from "@phosphor-icons/react";
import { useEffect, useId, useState } from "react";

/** One or more photos, from the camera or the gallery. */
export function PhotoInput({ files, onChange, most, label, hint }: { files: File[]; onChange: (f: File[]) => void; most: number; label: string; hint: string }) {
  const id = useId();
  const [over, setOver] = useState(false);
  const add = (list: FileList | null) => {
    const photos = [...(list ?? [])].filter((f) => f.type.startsWith("image/") || /\.(heic|heif)$/i.test(f.name));
    if (photos.length) onChange(most === 1 ? photos.slice(0, 1) : [...files, ...photos].slice(0, most));
  };
  return (
    <div className="photos">
      {files.map((f, i) => (
        <Preview key={`${f.name}${f.lastModified}${i}`} file={f} onRemove={() => onChange(files.filter((_, n) => n !== i))} />
      ))}
      {files.length < most && (
        <label
          htmlFor={id} className={`photo-add${over ? " over" : ""}${files.length ? " small" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}
        >
          <CameraIcon size={files.length ? 28 : 44} weight="fill" aria-hidden="true" />
          <strong>{files.length ? "Add another photo" : label}</strong>
          {!files.length && <span>{hint}</span>}
          <input id={id} type="file" accept="image/*,.heic,.heif" multiple={most > 1} onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        </label>
      )}
    </div>
  );
}

function Preview({ file, onRemove }: { file: File; onRemove: () => void }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const made = URL.createObjectURL(file);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);
  return (
    <div className="preview">
      {url && <img src={url} alt="The photo you chose" />}
      <button type="button" onClick={onRemove} aria-label="Remove this photo"><XIcon size={18} weight="bold" /></button>
    </div>
  );
}
