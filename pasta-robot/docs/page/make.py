"""Puts the order list into the plan page: template.html + bom/order_list.json -> index.html"""
from pathlib import Path

here = Path(__file__).parent
data = (here.parent.parent / "bom" / "order_list.json").read_text("utf8").replace("<", "\\u003c")
(here / "index.html").write_text((here / "template.html").read_text("utf8").replace("__DATA__", data), "utf8")
