# How well does it recognise things?

Measured on 29 December 2026 with the open [DreamBooth photos](https://github.com/google/dreambooth): 20 things such as a backpack, a teapot, a toy car and a pair of sunglasses, each photographed four to six times in different places, 107 photos together.

To make it hard, they were hidden among 3,061 photos of all 257 kinds in the public Caltech-256 set. Every photo was once the *lost* one, and every other photo of the same thing was once the only right one on the shelf. That makes 472 searches.

| Number of other photos | Right one in first place | In the first three |
| --- | --- | --- |
| 10 | 98.5% | 99.6% |
| 100 | 96.8% | 98.3% |
| 500 | 95.3% | 97.0% |
| 1,000 | 93.9% | 96.6% |
| 3,162 | 93.0% | 94.3% |

All mistakes were made with four of the twenty things: the sunglasses, a teapot, a vase and a bowl with berries. Things that are see-through, shiny, or look different from every side are the hard ones.

20 things is still a small test. Treat the percentages as a good impression, not as a promise.

## What made the difference

Measured on 20 photos of 10 things, before the larger test:

| Change | Right in first place |
| --- | --- |
| Whole photo, with the table | 18 of 20 |
| Only the object | 19 of 20 |
| Brighter, and averaged over four quarter turns | 20 of 20 |

## From a number to a decision

| | How alike (cosine) |
| --- | --- |
| Two photos of the same thing | 0.47 to 0.98, half of them above 0.89 |
| Two different things | 99% below 0.60, the highest 0.87 |

- `core/rules.py` turns this into a certainty. Around 0.80 it is a coin toss, and the kind, the colour, shared words and the second look move it.
- The second look counts small details that both photos share in the same arrangement. Two photos of the same thing share 25 or more in 56% of the pairs, up to 699, and often none when they show different sides. The most similar *wrong* thing never shared more than 23, in 107 tries. So 25 or more is strong evidence, and fewer says nothing.
- A description alone, or a time that does not fit, never makes a match certain.
- Naming the kind was right for 81% of 1,344 public photos of 21 kinds. The finder can correct it in two taps.

## Reading words

Every photo is read in four directions, because nobody knows which way up a thing lies. The word on the backpack of the demo is read right in each of them. Small, curved or handwritten words are often missed. Then the word is not hidden either, which is why a claim is only approved by itself when the owner's own photo shows a word that we did hide.

## Try it yourself

```bash
python tools/bench.py                                  # the demo photos
python tools/bench.py --others folder/with/photos      # hide them among your own
python tools/bench.py --things folder/with/folders     # your own things, one folder for each
```

## What could improve it

- More pairs, especially things that look alike but are not the same, to set the limits better.
- A newer model such as SigLIP 2 or DINOv2. The models are separate files, so only `vision/clip.py` would change.
