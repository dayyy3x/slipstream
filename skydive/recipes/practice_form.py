from ..harness.models import HarnessError
from . import recipe

COLORS = ("Red", "Green", "Blue")


@recipe("practice_form", "Fill the practice form, read every value back, and optionally submit it.", {
    "name": (str, True, "Full name to enter"),
    "color": (str, True, "Red, Green or Blue"),
    "submit": (str, False, "'yes' to press Submit; default no"),
})
def practice_form(s, name, color, submit="no"):
    if color not in COLORS or not 0 < len(name) <= 80:
        raise HarnessError("bad_params", "color must be Red, Green or Blue; name must be 1-80 characters")
    s.look()                                               # preconditions
    field = s.find("Full name", "edit")
    s.find("Color", "combobox"), s.find("Submit", "button")

    s.act("click", x=field["x"], y=field["y"], intent="Focus the name field")
    if field.get("value"):
        s.act("press_keys", keys="ctrl+a")
    s.act("type_text", text=name)
    s.act("press_keys", keys="tab")
    s.act("type_text", text=color)                         # type-ahead selects the option

    got = {k: s.find(k, role).get("value") for k, role in (("Full name", "edit"), ("Color", "combobox"))}      # postconditions
    if got != {"Full name": name, "Color": color}:
        raise HarnessError("recipe_mismatch", f"Values did not read back correctly: {got}")
    out = {"values": got, "submitted": False}
    if submit == "yes":
        b = s.find("Submit", "button")
        s.act("click", x=b["x"], y=b["y"], intent="Submit the practice form")
        text = " ".join(str(e.get("text") or e.get("name") or "") for e in s.obs.capture.elements)
        if f"Saved: {name}, {color}" not in text:
            raise HarnessError("recipe_mismatch", "No confirmation appeared after Submit.")
        out["submitted"] = True
    return out
