"""M6.7 portable recipe. Per-person approvals never travel with a recipe."""

STEPS = ('skin', 'recovery', 'relief', 'sculpt', 'color', 'finish')
STRENGTH = {'off': 0., 'light': .42, 'balanced': .73, 'strong': 1.}
FINISH = {'off': 0., 'light': .38, 'balanced': .70, 'strong': 1.}


def validate_recipe(recipe):
    if (not isinstance(recipe, dict) or set(recipe) != {'version', 'steps'}
            or recipe['version'] != 'M6.7' or not isinstance(recipe['steps'], dict)
            or set(recipe['steps']) != set(STEPS)):
        raise ValueError('Expected an M6.7 recipe with exactly six stages')
    for key, value in recipe['steps'].items():
        if type(value) is not str or value not in STRENGTH:
            raise ValueError('Invalid strength for '+key)
    return recipe
