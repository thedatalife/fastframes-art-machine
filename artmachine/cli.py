"""art-machine: make a film from a composition file.

    uv run art-machine doctor              what this Mac still needs
    uv run art-machine new NAME            start a composition from an example
    uv run art-machine check NAME          fill in, check and describe compositions/NAME.json
    uv run art-machine export NAME         make its track and mask pictures (no model)
    uv run art-machine render NAME         check, export if needed, render the film, measure it
    uv run art-machine measure NAME        how well the film followed its mask
    uv run art-machine ui                  open the page for fine tuning

A composition is one JSON file. An agent writes it; the page edits the same file; every other file is made from it.
"""
import argparse
import json
import shutil
import subprocess
import sys

from . import paths


def new(args):
    from . import composition
    source = paths.EXAMPLES / f"{args.like}.json"
    if not source.exists():
        raise SystemExit(f"There is no example called {args.like}. Examples: {', '.join(sorted(p.stem for p in paths.EXAMPLES.glob('*.json')))}")
    target = composition.path(args.name)
    if not composition.NAME.match(args.name):
        raise SystemExit("A name is lower-case letters, digits and _ only, up to 40.")
    if target.exists():
        raise SystemExit(f"{target} already exists.")
    paths.make()
    comp = json.loads(source.read_text())
    comp.update(name=args.name, title=args.name.replace("_", " ").title())
    target.write_text(json.dumps(comp, indent=1))
    print(f"{target}  (a copy of the example '{args.like}': change its sections, mask and words)")


def listing(args):
    from . import export
    print(f"workspace: {paths.WORK}")
    names = sorted(p.stem for p in paths.COMPS.glob("*.json") if not p.name.endswith(".export.json")) if paths.COMPS.is_dir() else []
    for name in names:
        film = paths.FILMS / f"{name}.mp4"
        state = "exported" if export.fresh(name) else "export is out of date" if (paths.COMPS / f"{name}.export.json").exists() else "not exported"
        print(f"  {name:<28} {state:<22} {'film: ' + paths.relative(film) if film.exists() else 'no film yet'}")
    if not names:
        print("  no compositions yet (uv run art-machine new NAME)")
    print("examples: " + ", ".join(sorted(p.stem for p in paths.EXAMPLES.glob("*.json"))))


def check(args):
    from . import composition
    composition.report(args.name)


def export(args):
    from . import composition, export as headless
    composition.report(args.name)
    headless.export(args.name)


def render(args):
    """One film, start to finish. The model is loaded in its own process so its memory is given back when it ends."""
    from . import composition, export as headless, measure, plan
    composition.report(args.name)
    if args.fresh or not headless.fresh(args.name):
        headless.export(args.name)
    else:
        print(f"{args.name}: the export is up to date")
    score = plan.write(args.name, args.seed)
    command = [sys.executable, "-m", "artmachine.score", str(score)] + (["--plan"] if args.plan else []) + (["--verbose"] if args.verbose else [])
    done = subprocess.run(command)
    if done.returncode:
        raise SystemExit(f"{args.name} was not rendered. If the memory guard refused, it said what is using the memory: "
                         "free some and run this again. Do not work around the guard.")
    if not args.plan:
        measure.measure(args.name)
        print(f"film   {paths.FILMS / (args.name + '.mp4')}\nsheet  {paths.FILMS / (args.name + '_sheet.jpg')}   (one frame every two seconds: look at this)")


def measure(args):
    from . import measure as m
    m.measure(args.name)


def ui(args):
    from . import server
    site = server.serve(args.port)
    print(f"Mask studio at http://127.0.0.1:{site.server_address[1]}   (compositions in {paths.COMPS}; Ctrl-C to stop)", flush=True)
    try:
        site.serve_forever()
    except KeyboardInterrupt:
        pass


def doctor(args):
    from . import doctor as d
    raise SystemExit(d.main(args.json))


def setup_model(args):
    from . import doctor as d
    d.setup_model()


def collect(args):
    from . import samples
    samples.collect()


def main():
    parser = argparse.ArgumentParser(prog="art-machine", description=__doc__.split("\n")[0], epilog=__doc__.split("\n", 2)[2],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, function, help, named=True):
        p = sub.add_parser(name, help=help)
        p.set_defaults(function=function)
        if named:
            p.add_argument("name", help="the composition's name: compositions/NAME.json in the workspace")
        return p

    add("doctor", doctor, "check what this Mac needs before a film can be made", named=False).add_argument("--json", action="store_true")
    add("setup-model", setup_model, "clone Apple's FastFrames code and apply the Mac patch (no weights)", named=False)
    add("samples", collect, "collect instrument recordings from this Mac's GarageBand sound library", named=False)
    add("list", listing, "the compositions in the workspace, and the examples", named=False)
    add("new", new, "start a composition from an example").add_argument("--like", default="starter", help="the example to copy (default: starter)")
    add("check", check, "fill in what is left out, name every problem and print the timeline")
    add("export", export, "make the track, the mask pictures and the mask video (no model)")
    p = add("render", render, "check, export if needed, render the film and measure it")
    p.add_argument("--seed", type=int, default=0, help="the model's starting noise (default 0); another seed is another take")
    p.add_argument("--fresh", action="store_true", help="export again even if the export is up to date")
    p.add_argument("--plan", action="store_true", help="stop after writing the plan; do not load the model")
    p.add_argument("--verbose", action="store_true")
    add("measure", measure, "how well a rendered film followed its mask")
    add("ui", ui, "serve the page for fine tuning", named=False).add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    if shutil.which("ffmpeg") is None and args.command not in ("doctor", "list", "check", "new", "setup-model"):
        raise SystemExit("ffmpeg was not found. Run: uv run art-machine doctor")
    args.function(args)


if __name__ == "__main__":
    main()
