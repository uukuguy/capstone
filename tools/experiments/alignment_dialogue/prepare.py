"""Stage a disposable App source copy. Never modify the installed App."""

import shutil
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
APP = ROOT / "packages/capstone-app"


def prepare():
    sys.path.insert(0, str(ROOT))
    from tools.experiments.state_loop.intent_cases import ORIGINAL

    (ROOT / "runs").mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=ROOT / "runs", prefix="dialogue-"))
    shutil.copytree(APP / "src", stage / "src")
    (stage / "src/question.json").write_text(json.dumps(ORIGINAL))
    (stage / "node_modules").symlink_to(APP / "node_modules", target_is_directory=True)
    for name in ("preview.jsx", "preview.css", "trials.json"):
        shutil.copyfile(HERE / name, stage / "src" / name)
    (stage / "index.html").write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="icon" href="data:,"><title>协作对齐 · 离线回放</title><div id="root"></div>'
        '<script type="module" src="/src/preview.jsx"></script></html>')
    (stage / "vite.config.mjs").write_text(
        "import react from '@vitejs/plugin-react'\nexport default {plugins:[react()],base:'./',"
        "build:{cssCodeSplit:false,assetsInlineLimit:10000000,rolldownOptions:{output:{codeSplitting:false}}}}")
    return stage


def bundle(stage):
    subprocess.run([stage / "node_modules/.bin/vite", "build"], cwd=stage, check=True)
    assets = stage / "dist/assets"
    script, = assets.glob("*.js")
    style, = assets.glob("*.css")
    js = script.read_text().replace("</script", r"<\/script")
    html = (stage / "index.html").read_text().replace(
        '<script type="module" src="/src/preview.jsx"></script>',
        f'<style>{style.read_text()}</style><script type="module">{js}</script>')
    output = stage / "alignment.html"
    output.write_text(html)
    return output


if __name__ == "__main__":
    stage = prepare()
    print(bundle(stage) if "--bundle" in sys.argv else stage)
