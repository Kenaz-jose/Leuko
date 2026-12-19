"""Find and merge duplicate concept notes. Stop the app first.

  python -m app.vault.merge_concepts suggest <book-id> [--no-embed] [--min-sim 0.85]
  python -m app.vault.merge_concepts merge   <book-id> <keep> <drop> [<drop> ...] [--dry-run]
  python -m app.vault.merge_concepts undo    <book-id>

Nothing is merged automatically: `suggest` only proposes, and the student decides.
A merge keeps everything the student wrote, rewrites every link to the old note so
nothing dangles, and records the old name as an alias, so a later doubt that raises
"series connection" lands on "series combination" instead of recreating the duplicate.
The old note and every changed file are first copied to <book>/.merged/<timestamp>/,
which is what `undo` restores from.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime
from itertools import combinations
from pathlib import Path

import yaml

from app.core.ids import slugify
from app.vault.chapters import chapter_of, concept_files

ASKED = "Asked about in"
STANDARD = ["In my words", "My links", "Question to think about", "Merged notes"]
STOP = {"of", "to", "the", "a", "an", "and", "in", "for", "on", "by", "with"}
_FM = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
_WIKI = re.compile(r"\[\[([^\]|#]+)")
_CONCEPTS = re.compile(r"(?m)^concepts:\s*(\[.*\])\s*$")


class MergeError(Exception):
    """A merge that cannot go ahead, with a message the student can read."""


# ---------------------------------------------------------------- reading notes

def _parse(text: str) -> tuple[str, dict[str, str]]:
    parts = re.split(r"(?m)^## (.+)\n?", text)
    return parts[0], {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts), 2)}


def _meta(head: str) -> dict:
    m = _FM.match(head)
    try:
        meta = yaml.safe_load(m.group(1)) if m else {}
    except yaml.YAMLError:
        meta = {}
    return meta if isinstance(meta, dict) else {}


def _title(path: Path, head: str) -> str:
    name = _meta(head).get("name")
    if name:
        return str(name)
    h1 = re.search(r"(?m)^# (.+)$", head)
    return h1.group(1).strip() if h1 else path.stem


def _target(book_dir: Path, path: Path) -> str:
    return f"books/{book_dir.name}/{path.relative_to(book_dir).with_suffix('').as_posix()}"


def _all_notes(book_dir: Path) -> list[Path]:
    return sorted(set((book_dir / "chapters").glob("*/**/*.md")))


def _resolve(book_dir: Path, name: str) -> Path:
    slug = slugify(name)
    for p in concept_files(book_dir):
        if p.stem == slug:
            return p
    raise MergeError(f'No concept note called "{name}" in this book.')


# ---------------------------------------------------------------- suggestions

def _tokens(title: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9]+", title.lower())
    return frozenset(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOP)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / norm if norm else 0.0


def _entry(path: Path) -> dict:
    head, sections = _parse(path.read_text(encoding="utf-8"))
    return {"stem": path.stem, "title": _title(path, head), "chapter": chapter_of(path),
            "words": bool(sections.get("In my words")),
            "doubts": len([l for l in sections.get(ASKED, "").splitlines() if l.startswith("- ")])}


def suggest_duplicates(book_dir: Path, use_embeddings: bool = True, min_sim: float = 0.85) -> list[dict]:
    """Pairs of concepts in the SAME chapter that look like one idea under two names."""
    entries = [_entry(p) for p in concept_files(book_dir)]
    by_chapter: dict[str, list[dict]] = {}
    for e in entries:
        by_chapter.setdefault(e["chapter"], []).append(e)

    vectors: dict[str, list[float]] = {}
    if use_embeddings and entries:
        try:
            from app.ingest.embedder import embed_documents   # needs Ollama running
            vectors = dict(zip((e["stem"] for e in entries),
                               embed_documents([e["title"] for e in entries])))
        except Exception as err:
            print(f"(skipping meaning check: {err})")

    found = []
    for chapter, group in by_chapter.items():
        for a, b in combinations(group, 2):
            ta, tb = _tokens(a["title"]), _tokens(b["title"])
            if ta < tb or tb < ta:
                continue                       # "dielectric" vs "dielectric constant": different ideas
            reasons = []
            if ta and ta == tb:
                reasons.append("same words")
            ratio = difflib.SequenceMatcher(None, a["stem"], b["stem"]).ratio()
            if ratio >= 0.78 and not reasons:
                reasons.append(f"similar spelling {ratio:.2f}")
            if a["stem"] in vectors and b["stem"] in vectors:
                sim = _cosine(vectors[a["stem"]], vectors[b["stem"]])
                if sim >= min_sim:
                    reasons.append(f"similar meaning {sim:.2f}")
            if reasons:
                keep, drop = sorted((a, b), key=lambda e: (not e["words"], -e["doubts"], len(e["stem"])))
                found.append({"chapter": chapter, "keep": keep, "drop": drop, "why": ", ".join(reasons)})
    return found


# ---------------------------------------------------------------- merging

def _link_key(line: str) -> str:
    m = _WIKI.search(line)
    return m.group(1).strip() if m else " ".join(line.split()).lower()


def _union(first: str, second: str) -> str:
    lines = [l for l in first.splitlines() if l.strip()]
    seen = {_link_key(l) for l in lines}
    for l in second.splitlines():
        if l.strip() and _link_key(l) not in seen:
            seen.add(_link_key(l))
            lines.append(l)
    return "\n".join(lines)


def _dedupe_list(text: str) -> str:
    """Drop repeated list lines that point at the same note (hubs and concept notes only)."""
    seen, out = set(), []
    for line in text.split("\n"):
        if line.startswith("- ") and _WIKI.search(line):
            key = _link_key(line)
            if key in seen:
                continue
            seen.add(key)
        out.append(line)
    return "\n".join(out)


def _dedupe_related(text: str) -> str:
    def fix(m: re.Match) -> str:
        seen = set()

        def one(link: re.Match) -> str:
            key = _WIKI.search(link.group(0)).group(1).strip()
            if key in seen:
                return ""
            seen.add(key)
            return link.group(0)

        line = re.sub(r"\[\[[^\]]+\]\]", one, m.group(0))
        return re.sub(r" {2,}", " ", line).rstrip()
    return re.sub(r"(?m)^Related:.*$", fix, text)


def _set_aliases(head: str, aliases: list[str]) -> str:
    m = _FM.match(head)
    if not m:
        return head
    header = re.sub(r"(?m)^aliases:.*(?:\n[ \t]+-.*)*\n?", "", m.group(1))
    lines = header.rstrip("\n").split("\n")
    at = next((i + 1 for i, l in enumerate(lines) if l.startswith("name:")), len(lines))
    lines.insert(at, f"aliases: {json.dumps(aliases, ensure_ascii=False)}")
    return "---\n" + "\n".join(lines) + "\n---\n" + head[m.end():]


def _norm(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def _compose(book_dir: Path, keep: Path, drops: list[Path]) -> str:
    head, sections = _parse(keep.read_text(encoding="utf-8"))
    keep_title = _title(keep, head)
    aliases = [str(a) for a in (_meta(head).get("aliases") or [])]
    extra: list[tuple[str, str]] = []

    for d in drops:
        dhead, ds = _parse(d.read_text(encoding="utf-8"))
        title = _title(d, dhead)
        for a in [title, *[str(x) for x in (_meta(dhead).get("aliases") or [])]]:
            if _norm(a) != _norm(keep_title) and _norm(a) not in {_norm(x) for x in aliases}:
                aliases.append(a)
        mine = ds.get("In my words", "")
        if mine:
            if not sections.get("In my words"):
                sections["In my words"] = mine
            elif _norm(mine) != _norm(sections["In my words"]):
                extra.append((title, mine))              # the student's words are never dropped
        if ds.get("My links"):
            sections["My links"] = _union(sections.get("My links", ""), ds["My links"])
        if ds.get("Question to think about") and not sections.get("Question to think about"):
            sections["Question to think about"] = ds["Question to think about"]
        if ds.get(ASKED):
            sections[ASKED] = _union(sections.get(ASKED, ""), ds[ASKED])
        for name, body in ds.items():
            if name in STANDARD or name == ASKED or not body:
                continue
            sections[name] = f"{sections[name]}\n\n{body}" if sections.get(name) else body

    if extra:
        block = "\n\n".join(f'### From "{t}"\n{b}' for t, b in extra)
        sections["Merged notes"] = f'{sections["Merged notes"]}\n\n{block}' if sections.get("Merged notes") else block

    order = [k for k in STANDARD if k in sections]
    order += [k for k in sections if k not in STANDARD and k != ASKED]
    order += [ASKED] if sections.get(ASKED) else []
    body = "".join(f"## {k}\n{sections[k]}\n\n" for k in order if sections[k])
    return (_set_aliases(head, aliases).rstrip("\n") + "\n\n" + body).rstrip() + "\n"


def _rewrite(text: str, book_dir: Path, keep: Path, drops: list[Path],
             is_keep: bool, drop_slugs: set[str], keep_title: str) -> str:
    keep_target = _target(book_dir, keep)
    touched = is_keep
    for d in drops:
        full, stem = re.escape(_target(book_dir, d)), re.escape(d.stem)
        text, n = re.subn(rf"\[\[(?:{full}|{stem})((?:#[^\]|]*)?(?:\|[^\]]*)?)\]\]",
                          lambda m: f"[[{keep_target}{m.group(1)}]]", text)
        touched = touched or n > 0

    m = _FM.match(text)
    if m:                                   # doubt notes list their concepts by name
        c = _CONCEPTS.search(m.group(1))
        if c:
            try:
                names = json.loads(c.group(1))
            except json.JSONDecodeError:
                names = None
            if isinstance(names, list):
                out, seen = [], set()
                for n in names:
                    n = keep_title if slugify(str(n)) in drop_slugs else n
                    if slugify(str(n)) not in seen:
                        seen.add(slugify(str(n)))
                        out.append(n)
                if out != names:
                    new_line = f"concepts: {json.dumps(out, ensure_ascii=False)}"
                    header = m.group(1)[:c.start()] + new_line + m.group(1)[c.end():]
                    text = "---\n" + header + "\n---\n" + text[m.end():]

    if touched:                             # only notes that pointed at a merged concept are tidied
        if _meta(text).get("type") in ("chapter", "concept"):
            text = _dedupe_list(text)
        text = _dedupe_related(text)
    if is_keep:                             # a link from the note to itself is meaningless
        selfie = re.compile(rf"^[ \t]*(?:- )?\[\[{re.escape(keep_target)}[\]|#].*$\n?", re.MULTILINE)
        text = selfie.sub("", text)
    return text


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def merge_concepts(book_dir: Path, keep_name: str, drop_names: list[str], dry_run: bool = False) -> dict:
    keep = _resolve(book_dir, keep_name)
    drops = [_resolve(book_dir, n) for n in drop_names]
    if not drops:
        raise MergeError("Name at least one concept to merge into the kept one.")
    if keep in drops or len(set(drops)) != len(drops):
        raise MergeError("The kept concept cannot also be merged away, and each name can appear once.")
    chapters = {chapter_of(p) for p in [keep, *drops]}
    if len(chapters) > 1:
        raise MergeError("These concepts sit in different chapters (" + ", ".join(sorted(chapters)) + "). "
                         "Chapters stay separate on purpose; link them instead of merging them.")

    keep_head = _parse(keep.read_text(encoding="utf-8"))[0]
    keep_title = _title(keep, keep_head)
    drop_slugs = {d.stem for d in drops}
    for d in drops:
        drop_slugs |= {slugify(str(a)) for a in (_meta(_parse(d.read_text(encoding="utf-8"))[0]).get("aliases") or [])}

    new_text: dict[Path, str] = {}
    for note in _all_notes(book_dir):
        if note in drops:
            continue
        original = note.read_text(encoding="utf-8") if note.stat().st_size else ""
        if not original.strip():
            continue
        source = _compose(book_dir, keep, drops) if note == keep else original
        updated = _rewrite(source, book_dir, keep, drops, note == keep, drop_slugs, keep_title)
        if updated != original:
            new_text[note] = updated

    report = {"keep": keep.stem, "dropped": [d.stem for d in drops], "chapter": chapter_of(keep),
              "changed": [str(p.relative_to(book_dir)) for p in new_text],
              "removed": [str(d.relative_to(book_dir)) for d in drops]}
    if dry_run:
        return report

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")   # never shared by two merges
    store = book_dir / ".merged" / stamp
    for p in [*new_text, *drops]:                       # originals first, so undo is always possible
        dst = store / "files" / p.relative_to(book_dir)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
    (store / "log.json").write_text(json.dumps({
        **report, "after": {str(p.relative_to(book_dir)): _sha(t) for p, t in new_text.items()}},
        indent=1), encoding="utf-8")

    for p, text in new_text.items():
        tmp = p.with_name(f".{p.name}.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(p)
    for d in drops:
        d.unlink()
    report["backup"] = str(store)
    return report


def undo_last_merge(book_dir: Path) -> dict:
    root = book_dir / ".merged"
    stores = sorted(d for d in root.glob("*") if d.is_dir() and not d.name.endswith("-undone")) if root.exists() else []
    if not stores:
        raise MergeError("There is no merge to undo.")
    store = stores[-1]
    log = json.loads((store / "log.json").read_text(encoding="utf-8"))
    restored, skipped = [], []
    for src in sorted((store / "files").rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(store / "files")
        target = book_dir / rel
        expected = log["after"].get(str(rel))
        if expected and target.exists() and _sha(target.read_text(encoding="utf-8")) != expected:
            skipped.append(str(rel))                    # edited since the merge: keep the student's edit
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        restored.append(str(rel))
    store.rename(store.with_name(store.name + "-undone"))
    return {"restored": restored, "skipped": skipped}


# ---------------------------------------------------------------- command line

def _flag(args: list[str], name: str) -> bool:
    if name in args:
        args.remove(name)
        return True
    return False


def main(args: list[str]) -> None:
    from app.vault.books import find_book_dir
    if len(args) < 2 or args[0] not in ("suggest", "merge", "undo"):
        sys.exit(__doc__)
    command, book_id, *rest = args
    book_dir = find_book_dir(book_id)
    if not book_dir:
        sys.exit(f"No book with id {book_id}.")
    try:
        if command == "suggest":
            no_embed = _flag(rest, "--no-embed")
            min_sim = float(rest[rest.index("--min-sim") + 1]) if "--min-sim" in rest else 0.85
            found = suggest_duplicates(book_dir, not no_embed, min_sim)
            for f in found:
                k, d = f["keep"], f["drop"]
                print(f'{f["chapter"]}: "{d["title"]}" ({d["doubts"]} doubts) looks like "{k["title"]}" '
                      f'({k["doubts"]} doubts{", has your words" if k["words"] else ""}) [{f["why"]}]')
                print(f'   python -m app.vault.merge_concepts merge {book_id} {k["stem"]} {d["stem"]} --dry-run')
            if not found:
                print("No likely duplicates found.")
        elif command == "merge":
            dry = _flag(rest, "--dry-run")
            r = merge_concepts(book_dir, rest[0], rest[1:], dry)
            verb = "Would merge" if dry else "Merged"
            print(f'{verb} {", ".join(r["dropped"])} into {r["keep"]} ({r["chapter"]}).')
            print(f'{len(r["changed"])} notes updated; {len(r["removed"])} removed.')
            if dry:
                print("Notes that would change:", *r["changed"], sep="\n  ")
            else:
                print("Undo with: python -m app.vault.merge_concepts undo", book_id)
        else:
            r = undo_last_merge(book_dir)
            print(f'Restored {len(r["restored"])} notes.')
            if r["skipped"]:
                print("Left alone because you edited them after the merge:", *r["skipped"], sep="\n  ")
    except MergeError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])
