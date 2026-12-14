from pathlib import Path

p = Path("README.md")
t = p.read_text(encoding="utf-8")
t = t.replace("\ufeff", "")
t = t.replace("\u00e2\u201d\u0153\u00e2\u201d\u20ac\u00e2\u201d\u20ac", "|--")
t = t.replace("\u00e2\u201d\u201d\u00e2\u201d\u20ac\u00e2\u201d\u20ac", "\\--")
t = t.replace("\u00e2\u20ac\u201d", "-")
t = t.replace("\u00e2\u20ac\u201c", "-")
p.write_text(t, encoding="utf-8")
print("cleaned")
