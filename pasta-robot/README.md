# Morano pasta robot

A machine that boils the pasta, builds the sauce, tosses, adds the cheese, pours into a bowl and rinses
itself. Staff load ingredients, take bowls and garnish.

**Where it stands: designed and tested in simulation. Nothing has been bought, built or cooked.**

| Read | For |
|---|---|
| `docs/BUILD.md` | What to do first, bench test, assembly, wiring, commissioning, cleaning |
| `docs/QUOTES.md` | Ready messages for suppliers |
| `bom/order_list.csv` | Everything to order, with links, by stage |
| `docs/SAFETY.md` | Dangers, allergens, rules to clear up |
| `docs/TEST_LOG.md` | What failed in testing, what was changed, latest results |
| `docs/SPEC.md` | Dimensions and layout |

## Try the program
Needs Python 3.13 or newer and nothing else.

    python3 -m morano demo        # kitchen screen with a simulated machine: http://127.0.0.1:8080
    ./run_tests.sh                # all tests, about 40 seconds (needs pytest)
    python3 tests/what_if.py      # how wrong can the assumptions be?
    python3 tests/chaos.py 40     # bad nights with random faults

## Change something
- A recipe: `morano/recipes.toml`, in teaspoons, tablespoons and grams like your own documents.
- A portion, boiling time, temperature or angle: `morano/machine.toml`.
- Which part sits on which cable: `morano/wiring.toml`.
