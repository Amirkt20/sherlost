"""The people of the demo. They are ordinary accounts, made only when DEMO=1, so everybody can look through their eyes.

Their password is public. So nobody can change these accounts, and they stop working as soon as the demo is off.
"""

PASSWORD = "just looking around"
PEOPLE = (
    {"name": "Mila", "email": "mila@demo.example", "about": "lost her blue backpack"},
    {"name": "Sam", "email": "sam@demo.example", "about": "finds things on the way to work"},
    {"name": "Joris", "email": "joris@demo.example", "about": "works at the desk of Riverside Station"},
    {"name": "Ada", "email": "ada@demo.example", "about": "manages Riverside Station"},
    {"name": "Noor", "email": "noor@riverside-university.example", "about": "studies at Riverside University"},
)
SHARED = frozenset(p["email"] for p in PEOPLE)
