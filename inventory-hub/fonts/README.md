# Fonts FCC draws its labels with

`label_render.py` draws every label FCC prints with these two fonts:

| File | Font | Version |
|------|------|---------|
| `LiberationSans-Regular.ttf` | Liberation Sans Regular | 2.1.5 |
| `LiberationSans-Bold.ttf` | Liberation Sans Bold | 2.1.5 |

Liberation Sans has the same letter widths as Arial, the font of the P-touch label templates, so
a copy of a template keeps its line breaks and sizes. Its letters are drawn on the printer's own
grid by FreeType, from the font's own hinting (Group 70b's test strips, 2026-12-15).

The fonts are under the SIL Open Font License 1.1, which allows bundling them with software:
`OFL.txt` holds their copyright notices and the licence, and must stay beside them. They were
taken unchanged from Debian's `fonts-liberation` 2.1.5 package (upstream:
https://github.com/liberationfonts). "Liberation" is a Reserved Font Name: a changed copy of these
files must be renamed.
