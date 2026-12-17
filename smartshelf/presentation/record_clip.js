// Records the 30 s captioned clip of viewer/sim_viewer.html (Playwright). Output: vid/*.webm; convert with ffmpeg
// (see README). Usage: node presentation/record_clip.js /absolute/path/to/viewer/sim_viewer.html
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 810 }, deviceScaleFactor: 1,
                                   recordVideo: { dir: 'vid', size: { width: 1440, height: 810 } }, colorScheme: 'light' });
  const p = await ctx.newPage();
  const t0 = Date.now();
  await p.goto('file://' + process.argv[2]);
  await p.waitForTimeout(800);
  await p.addStyleTag({ content: `#cap{position:fixed;left:0;right:0;top:0;z-index:99;background:#15202E;color:#F3F1EA;
    font:600 21px/1.35 system-ui,sans-serif;padding:14px 24px;min-height:62px;box-sizing:border-box}
    #cap b{color:#7FB2F0} #speeds, #nextev, #nextbad {visibility:hidden}` });
  await p.evaluate(() => { const d = document.createElement('div'); d.id = 'cap'; document.body.appendChild(d); });
  const cap = (html) => p.evaluate(h => { document.getElementById('cap').innerHTML = h; }, html);
  const at = (hms) => { const [h, m, s] = hms.split(':').map(Number); return (h - 8) * 3600 + m * 60 + s; };
  const go = (hms, spd, play) => p.evaluate(([t, s, pl]) => { seek(t); speed = s; playing = pl;
    document.getElementById('play').textContent = pl ? 'Pause' : 'Play'; last = null; }, [at(hms), spd, play]);
  const lead = Date.now() - t0;            // loading time, trimmed later
  // 1) what you are looking at (4.5 s)
  await go('08:18:50', 30, false);
  await cap('Simulated pharmacy shelf, 4 slots. <b>Left number</b> = boxes really on the plate (the simulator’s truth). ' +
            '<b>Right number</b> = what the kit counts, using only raw scale readings.');
  await p.waitForTimeout(4500);
  // 2) misplaced box, slot 3 (7.5 s at 30x)
  await go('08:18:58', 15, true);
  await cap('08:19 · A customer leaves a 30 g box in <b>slot 3</b> (70 g boxes). It appears as an orange “?” box. ' +
            'The kit keeps its count right and flags “possible misplace”. (15× speed)');
  await p.waitForTimeout(7500);
  // 3) ordinary traffic at 600x (8 s = 80 min)
  await go('09:00:00', 600, true);
  await cap('Played 600× faster: each second is 10 minutes of the day. Boxes are taken and restocked; ' +
            'both numbers move together.');
  await p.waitForTimeout(8000);
  // 4) an honest miss and recovery, slot 4 (10 s at 60x)
  await go('15:53:05', 60, true);
  await cap('15:53 · <b>A real miss, slot 4:</b> 3 heavy boxes taken, their weight fits no whole count. The kit alerts and ' +
            'shows the wrong number for ~5 min, then corrects itself by weighing the whole slot. (60× speed)');
  await p.waitForTimeout(10000);
  await p.evaluate(() => { playing = false; });
  await p.waitForTimeout(300);
  const vpath = await p.video().path();
  await ctx.close(); await b.close();
  console.log(JSON.stringify({ video: vpath, lead_ms: lead }));
})();
