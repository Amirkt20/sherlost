"""The kinds of things people lose, and what the app calls their colours."""
import re

# What people lose, and how a photo of it could be described. A kind may have several descriptions.
KINDS: dict[str, tuple[str, ...]] = {
    "Phone": ("a smartphone", "a phone in a phone case"), "Tablet": ("a tablet computer",),
    "Laptop": ("an open laptop computer with a keyboard and screen", "a closed laptop computer"),
    "Earbuds": ("a small case for wireless earbuds",), "Headphones": ("over-ear headphones",),
    "Charger": ("a phone charger", "a charging cable"), "Power bank": ("a power bank battery",),
    "Speaker": ("a portable bluetooth speaker",), "Camera": ("a camera",), "Computer mouse": ("a computer mouse",),
    "Keyboard": ("a computer keyboard",), "USB stick": ("a usb flash drive",), "Calculator": ("a pocket calculator",),
    "Game console": ("a handheld game console", "a game controller"),
    "Backpack": ("a backpack",), "Handbag": ("a handbag",), "Tote bag": ("a canvas tote bag",), "Suitcase": ("a suitcase",),
    "Sports bag": ("a gym bag",), "Paper bag": ("a crumpled paper bag", "a plastic shopping bag"),
    "Wallet": ("a leather wallet", "a card holder"), "Pencil case": ("a pencil case",),
    "Keys": ("a bunch of keys on a key ring", "a single metal key", "a key with a plastic head"),
    "Card": ("a plastic id card", "a bank card"), "Passport": ("a passport",),
    "Glasses": ("a pair of eyeglasses", "a pair of reading glasses"), "Sunglasses": ("a pair of sunglasses",),
    "Watch": ("a wristwatch",), "Clock": ("an alarm clock with a big dial",), "Ring": ("a finger ring",), "Necklace": ("a necklace",), "Bracelet": ("a bracelet",),
    "Umbrella": ("an umbrella",), "Cosmetics": ("a lipstick", "a perfume bottle"),
    "Medicine": ("a plastic medicine bottle of tablets", "a small pill bottle with a screw cap", "a tube of effervescent vitamin tablets", "a box of pills"),
    "Jacket": ("a jacket", "a puffer coat"), "Hoodie": ("a hoodie sweatshirt",), "Shirt": ("a t-shirt",), "Trousers": ("a pair of trousers",),
    "Scarf": ("a knitted scarf",), "Hat": ("a hat", "a baseball cap"), "Gloves": ("a pair of gloves",),
    "Shoes": ("a sports shoe", "a leather shoe"), "Boots": ("a tall leather boot", "a lace-up ankle boot"), "Socks": ("a pair of socks",),
    "Bottle": ("a reusable water bottle", "a thermos flask with a screw lid", "a metal drinking bottle"),
    "Cup": ("a glass cup of tea with a handle", "a coffee mug", "a drinking glass"), "Drink": ("a can of soda",),
    "Lunch box": ("a lunch box",), "Snack": ("a chocolate bar in its wrapper", "a bag of crisps"),
    "Chewing gum": ("a plastic jar of chewing gum", "a pot of mint chewing gum"),
    "Book": ("a book",), "Notebook": ("a paper notebook",), "Pen": ("a pen",),
    "Toy": ("a soft toy", "a doll", "a toy robot", "a toy car with a driver"), "Bike light": ("a bicycle light",), "Helmet": ("a bicycle helmet",),
    "Lock": ("a bicycle lock", "a padlock"), "Ball": ("a ball",), "Racket": ("a tennis racket",),
    "Skateboard": ("a skateboard",), "Instrument": ("a musical instrument",),
    "Heater or fan": ("an electric fan heater",), "Decoration": ("a small decorated christmas tree", "an ornament"),
}

# A clear photo of a key is enough to copy it, and cards and medicine say who somebody is.
# Other people see a drawing instead of the photo.
PRIVATE = {"Keys", "Card", "Passport", "Medicine"}
RISKY = {"Keys", "Card", "Passport"}  # hidden even when it only might be one

COLOURS = ("black", "white", "grey", "red", "orange", "yellow", "green", "teal", "blue", "navy", "purple", "pink", "brown", "beige")


def _words(text: str) -> set[str]:
    return {w.removesuffix("s") for w in re.findall(r"[a-z]{3,}", text.lower().replace("gray", "grey"))} - {"with", "and", "the", "for", "that"}


def fitting(say: str, kind: str | None, colours: list[str]) -> int:
    """How many of the words name the kind or the colour. Far less clever than the model, but it needs no worker."""
    return len(_words(say) & _words(" ".join([kind or "", *KINDS.get(kind or "", ()), *colours])))
