# How well does it recognise things?

Measured on 29 December 2026 with 17 everyday things: a pot of gum, earbuds, a chocolate bar, a mouse, a laptop, a heater, a speaker, a small tree, a cup of tea, two bottles, a flask, a paper bag, a tube, a jacket and two keys. Each was photographed twice from different sides, some in different rooms, in the evening.

To make it hard, these 34 photos were hidden among 2,464 other photos from 44 kinds of the public Caltech-256 set, such as mice, laptops, mugs, bottles and umbrellas. For each photo Sherlost had to find the other photo of the same thing.

| Number of other photos | Right one in first place |
| --- | --- |
| 10 | 100% |
| 100 | 99% |
| 500 | 98% |
| 1,000 | 96% |
| 2,464 | 94% (32 of 34) |

In the largest test the right one was always among the first three. The two that came third were both photos of a black speaker in a dark room.

34 photos is a small test. Treat the percentages as a first impression, not as a promise.

## What made the difference

| Change | Effect on the first 20 photos |
| --- | --- |
| Whole photo, with the table | 18 of 20 |
| Only the object | 19 of 20 |
| Brighter, and averaged over four quarter turns | 20 of 20 |

## From a number to a decision

| | How alike (cosine) |
| --- | --- |
| Two photos of the same thing | 0.70 to 0.94, half of them above 0.88 |
| Two different things | 99% below 0.62, the highest 0.85 (black earbuds and a black computer mouse) |

- `core/rules.py` turns this into a certainty. Around 0.80 it is a coin toss, and the kind, the colour, shared words and the second look move it.
- The second look counts small details that both photos share in the same arrangement. Different things never shared more than 16. The same thing shared up to 325 when both photos showed the same side, and none when they did not. So 25 or more is strong evidence, and fewer says nothing.
- A description alone, or a time that does not fit, never makes a match certain.
- Naming the kind was right for 82% of 1,344 public photos of 21 kinds. The finder can correct it in two taps.

## Try it yourself

```bash
python tools/bench.py                              # the demo photos
python tools/bench.py --others folder/with/photos  # hide them among your own
```

## What could improve it

- More pairs, especially things that look alike but are not the same, to set the limits better.
- A newer model such as SigLIP 2 or DINOv2. The models are separate files, so only `vision/clip.py` would change.
