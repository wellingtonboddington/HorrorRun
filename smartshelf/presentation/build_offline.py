"""Builds presentation/slides.html: an offline copy of the results deck.

The deck's source is presentation/deck/ (the same slide files as the online deck).
Uploaded chart images are swapped for the local PNGs in results/figures/.

    python presentation/build_offline.py
Then open presentation/slides.html: arrow keys or click to move, F for full screen,
N to show the speaker notes.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DECK = os.path.join(HERE, "deck")
# online asset id -> local figure (relative to presentation/)
IMAGES = {
    "68cb9479d6db8ce99e0e5f19112a534a": "../results/figures/deck_targets.png",
    "0091475dd99c041979746c485c286e7b": "../results/figures/deck_tradeoff.png",
    "2acbddcf289b5c57939d33ac3c032f45": "../results/figures/deck_abs_heat.png",
    "f050076060e46f3c58343da3a9d199a3": "../results/figures/deck_camera_compare.png",
    "5b231fa58e97b3df5f1fd0fb2cbdbb4b": "../results/figures/deck_blind_spots.png",
    "2b16a285f9fdb7de059bc17be6cbec2b": "../results/figures/deck_dates.png",
    "50793bbb7dea959c2b9bb3e7b971069d": "../results/figures/deck_multiday.png",
    "4fd3e17cf15e45844a8934458d51ce98": "../results/figures/deck_camera_controls.png",
}


def main():
    meta = json.load(open(os.path.join(DECK, "deck.json"), encoding="utf-8"))
    css = open(os.path.join(DECK, "deck.css"), encoding="utf-8").read()
    slides = []
    for sid in meta["order"]:
        html = open(os.path.join(DECK, "slides", f"{sid}.html"), encoding="utf-8").read()
        for blob, local in IMAGES.items():
            html = html.replace(f"/_blob/{blob}", local)
        html = re.sub(r'<x-shape kind="arrow-right"[^>]*></x-shape>', '<span class="arr">→</span>', html)
        slides.append(html)
    fonts = "&".join("family=" + f["href"].split("family=")[1].split("&")[0] for f in meta["faces"].values())
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{meta['title']}</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?{fonts}&display=swap">
<style>
{css}
html, body {{ margin: 0; height: 100%; background: #0b0d12; overflow: hidden; }}
#stage {{ position: absolute; left: 50%; top: 50%; width: 1920px; height: 1080px; transform-origin: 0 0; }}
#stage > section {{ position: absolute; inset: 0; box-sizing: border-box; width: 1920px; height: 1080px; display: none; overflow: hidden; }}
#stage > section.on {{ display: block; }}
section > * {{ position: relative; }}
section .foot {{ position: absolute; }}
.flow .arr {{ align-self: center; font-size: 40px; color: #9AA6B5; margin: 0 10px; }}
aside {{ display: none; }}
body.notes section.on aside {{ display: block; position: absolute; left: 0; right: 0; bottom: 0; background: #FFF8D6;
  color: #222; font-size: 26px; padding: 20px 128px; }}
#hud {{ position: fixed; right: 14px; bottom: 10px; color: #8892a0; font: 14px system-ui, sans-serif; }}
</style></head><body>
<div id="stage">
{''.join(slides)}
</div>
<div id="hud"></div>
<script>
const S = [...document.querySelectorAll('#stage > section')], stage = document.getElementById('stage');
let i = Math.max(0, Math.min(S.length - 1, (parseInt(location.hash.slice(1)) || 1) - 1));
function fit() {{ const k = Math.min(innerWidth / 1920, innerHeight / 1080);
  stage.style.transform = `scale(${{k}}) translate(-960px, -540px)`; }}
function show() {{ S.forEach((s, j) => s.classList.toggle('on', j === i));
  document.getElementById('hud').textContent = `${{i + 1}} / ${{S.length}}  ·  arrows: move  ·  N: notes  ·  F: full screen`;
  history.replaceState(null, '', '#' + (i + 1)); }}
addEventListener('resize', fit);
addEventListener('keydown', e => {{
  if (['ArrowRight', 'PageDown', ' '].includes(e.key)) i = Math.min(S.length - 1, i + 1);
  else if (['ArrowLeft', 'PageUp'].includes(e.key)) i = Math.max(0, i - 1);
  else if (e.key === 'n' || e.key === 'N') document.body.classList.toggle('notes');
  else if (e.key === 'f' || e.key === 'F') document.documentElement.requestFullscreen?.();
  else return;
  show(); }});
addEventListener('click', e => {{ i = e.clientX > innerWidth / 3 ? Math.min(S.length - 1, i + 1) : Math.max(0, i - 1); show(); }});
fit(); show();
</script></body></html>"""
    out = os.path.join(HERE, "slides.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print("wrote", out)


if __name__ == "__main__":
    main()
