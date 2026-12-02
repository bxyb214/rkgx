#!/usr/bin/env python3
"""Parse OCR text pages of the 高项 question bank into structured JSON.

Input : data/pages/page_XXX.txt (produced by tools/ocr)
Output: data/questions.json, data/report.txt
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES_DIR = os.environ.get("OCR_PAGES_DIR") or os.path.join(ROOT, "data", "pages")
OUT_JSON = os.environ.get("OUT_JSON_PATH") or os.path.join(ROOT, "server", "seed", "questions.json")
OUT_REPORT = os.environ.get("OUT_REPORT_PATH") or os.path.join(ROOT, "data", "report.txt")
CORRECTIONS_PATH = os.path.join(ROOT, "data", "corrections.json")

# ---------------------------------------------------------------- cleaning
def is_header(s: str, line_index: int) -> bool:
    if not s:
        return True
    low = s.lower()
    if "yeren" in low or "taobao" in low:
        return True
    if re.search(r"专业信息系统项目管理师培训", s):
        return True
    if re.search(r"公众号[:：]?\s*野人老师", s):
        return True
    if "淘宝店铺" in s or "扫码购课" in s:
        return True
    if re.fullmatch(r"[野入人师老帅\s]{2,6}[。.]?", s):
        return True
    if re.fullmatch(r"[0Oo。.\s]{1,4}", s) and line_index < 3:
        return True
    return False


def clean_line(s: str) -> str:
    s = s.replace("　", " ").strip()
    # Conservative OCR fixes for recurring confusions in this scanned book.
    # (Checked that these characters do not occur legitimately in the text.)
    s = s.replace("钓", "的")
    s = s.replace("旳", "的").replace("昀", "的")
    s = s.replace("厍", "库").replace("冬", "图").replace("刀", "力")
    s = s.replace("崙", "器").replace("贞", "员")
    s = s.replace("野入老师", "野人老师")
    s = s.replace("凶络", "网络").replace("网终", "网络")
    s = s.replace("千系人", "干系人")
    s = s.replace("表还", "表述").replace("描还", "描述")
    s = re.sub(r"便\s*用", "使用", s)
    s = re.sub(r"便\s*其", "使其", s)
    s = re.sub(r"美\s*注", "关注", s)
    s = re.sub(r"分\s*势", "劣势", s)
    s = re.sub(r"开\s*级", "升级", s)
    s = re.sub(r"提\s*开", "提升", s)
    s = re.sub(r"提\s*局", "提高", s)
    s = re.sub(r"质\s*重", "质量", s)
    s = re.sub(r"随\s*看", "随着", s)
    s = re.sub(r"部\s*著", "部署", s)
    s = s.replace("万格", "方格").replace("顺厚", "顺序")
    s = re.sub(r"万\s*面", "方面", s)
    s = re.sub(r"万\s*法", "方法", s)
    s = re.sub(r"万\s*式", "方式", s)
    s = re.sub(r"万\s*位", "方位", s)
    s = re.sub(r"万\s*向", "方向", s)
    # 贡献 is a real word; every other 贡 in this book is an OCR error for 责.
    s = s.replace("贡献", "\x00GONGXIAN\x00")
    s = s.replace("贡", "责")
    s = s.replace("\x00GONGXIAN\x00", "贡献")
    return s


def load_lines():
    lines = []  # (page_no, text)
    for path in sorted(glob.glob(os.path.join(PAGES_DIR, "page_*.txt"))):
        page_no = int(re.search(r"page_(\d+)", path).group(1))
        if page_no < 7:  # cover / copyright / TOC
            continue
        with open(path, encoding="utf-8") as fh:
            raw = [ln.rstrip() for ln in fh]
        # drop footer page number near the bottom
        for idx in range(len(raw) - 1, max(len(raw) - 4, -1), -1):
            if raw[idx].strip() and re.fullmatch(r"[—\-–－]?\s*\d{1,3}\s*[—\-–－]?", raw[idx].strip()):
                raw = raw[:idx] + raw[idx + 1:]
                break
        for i, ln in enumerate(raw):
            s = clean_line(ln)
            if is_header(s, i):
                continue
            lines.append((page_no, s))
    return lines

# ---------------------------------------------------------------- patterns
CHAPTER_RE = re.compile(r"^第\s*(\d{1,2})\s*章\s*[：:.·、\s]*(.*)$")
SECTION_RE = re.compile(r"^(\d{1,2})\s*[.．]\s*(\d{1,2})\s*[、.．:：]?\s*(\S.*)$")
QUESTION_RE = re.compile(r"^试题\s*(\d{1,3})\s*[-—－–~]\s*(.*)$")
ANSWER_RE = re.compile(r"(?:【|\[|〔)?\s*答\s*案\s*(?:】|\]|〕)\s*[:：]?\s*([A-Ea-e])(?![A-Za-z0-9])")
SUB_ANSWER_RE = re.compile(
    r"(?:【|\[|〔)?\s*答\s*案\s*(?:】|\]|〕)?\s*[（(]\s*1\s*[）)]\s*([A-Ea-e])\s*"
    r"[（(]\s*2\s*[）)]\s*([A-Ea-e])")
ANSWER_FALLBACK_RE = re.compile(r"(?:参考答案|正确答案|答案)\s*(?:为|是|选)?\s*([A-Ea-e])(?!\s*[A-Za-z0-9])")
ANALYSIS_RE = re.compile(r"(?:【|\[|〔)?\s*解\s*析\s*(?:】|\]|〕|[Jj]|[:：])?\s*")
OPTION_RE = re.compile(r"(?<![A-Za-z0-9])([A-Ea-e])\s*[.．]\s*")
NEEDS_IMAGE_RE = re.compile(r"(?:如下图|下图|如图|图示|下表|如下表|下表格|图\s*\d+)")
NOISE_PREFIX_RE = re.compile(r"^[XQxq×✕今、•·。°. \t]{1,3}(?=[A-Ea-e][.．])")


def join_cn(parts):
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and out[-1].isascii() and out[-1].isalnum() and part[0].isascii() and part[0].isalnum():
            out += " "
        out += part
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def clean_source(raw: str) -> str:
    raw = raw.strip()
    raw = re.sub(r"^[【\[（(〔]+", "", raw)
    raw = re.sub(r"[】\]）)〕.。\s]+$", "", raw)
    return raw.strip()


def parse_options(body: str):
    """Split a question body into stem + options using ordered A-E markers."""
    body = "\n".join(NOISE_PREFIX_RE.sub("", ln) for ln in body.split("\n"))
    candidates = [(m.start(), m.end(), m.group(1).upper()) for m in OPTION_RE.finditer(body)]
    seq = []
    expected = "A"
    for start, end, letter in candidates:
        if letter == expected:
            seq.append((start, end, letter))
            expected = chr(ord(expected) + 1)
            if expected > "E":
                break
    if not seq:
        return body.strip(), {}, False
    stem = body[: seq[0][0]]
    options = {}
    for i, (start, end, letter) in enumerate(seq):
        stop = seq[i + 1][0] if i + 1 < len(seq) else len(body)
        options[letter] = join_cn(body[end:stop].split("\n"))
    # OCR sometimes puts an option at the end of the stem line (two-line option
    # layouts). Recover any missing letter from the stem text.
    for letter in "ABCDE":
        if letter in options:
            continue
        mm = re.search(r"(?<![A-Za-z0-9])" + letter + r"\s*[.．、:：]\s*", stem)
        if not mm:
            continue
        line_end = stem.find("\n", mm.end())
        if line_end == -1:
            line_end = len(stem)
        options[letter] = join_cn(stem[mm.end():line_end].split("\n"))
        stem = stem[:mm.start()] + stem[line_end:]
    stem = re.sub(r"[°•]\s*$", "", stem.strip())
    complete = all(k in options and options[k] for k in "ABCD")
    return join_cn(stem.split("\n")), options, complete


def main():
    lines = load_lines()
    chapters = {}
    questions = []
    flags = []

    chapter_no = None
    chapter_title = ""
    section = ""
    section_title = ""
    current = None
    current_page = None

    corrections = {}
    if os.path.exists(CORRECTIONS_PATH):
        with open(CORRECTIONS_PATH, encoding="utf-8") as fh:
            corrections = json.load(fh)

    def add_question(stem, options, answer, analysis, src_number=None):
        key = f"{current['page']}:{src_number if src_number is not None else current['number']}"
        fix = corrections.get(key, {})
        if "options" in fix:
            options = {**options, **fix["options"]}
        if "answer" in fix:
            answer = fix["answer"]
        if "stem" in fix:
            stem = fix["stem"]
        q = {
            "id": len(questions) + 1,
            "chapter": current["chapter"],
            "chapter_title": current["chapter_title"],
            "section": current["section"],
            "section_title": current["section_title"],
            "source": current["source"],
            "number": src_number if src_number is not None else current["number"],
            "stem": stem,
            "options": options,
            "answer": answer,
            "analysis": analysis,
            "page": current["page"],
        }
        q["needs_image"] = bool(NEEDS_IMAGE_RE.search(stem))
        if "needs_image" in fix:
            q["needs_image"] = bool(fix["needs_image"])
        q["image_page"] = q["page"] if q["needs_image"] else None
        q["image_file"] = fix.get("image_file")
        questions.append(q)
        problems = []
        if answer is None:
            problems.append("missing-answer")
        if not all(k in options and options[k] for k in "ABCD"):
            problems.append("options")
        if answer and options and answer not in options:
            problems.append("answer-not-in-options")
        if not stem:
            problems.append("empty-stem")
        if not analysis:
            problems.append("no-analysis")
        if q["needs_image"]:
            problems.append("image")
        if current.get("answer_fallback"):
            problems.append("answer-fallback")
        if problems:
            flags.append((q["id"], current["page"], ",".join(problems),
                          stem[:40], options, answer))

    def mark_blank(text, n):
        out, idx, count = [], 0, 0
        for mm in re.finditer(r"（）|\(\s*\)", text):
            count += 1
            out.append(text[idx:mm.start()])
            out.append(f"（第{n}空）" if count == n else mm.group(0))
            idx = mm.end()
        out.append(text[idx:])
        result = "".join(out)
        if count < n:
            result += f"（第{n}小题）"
        return result

    def finish_q():
        nonlocal current
        if not current:
            return
        body = "\n".join(current["body"]).strip()
        sub = SUB_ANSWER_RE.search(body)
        if sub:
            # Two-part question: stem, options set (1), options set (2).
            main = body[:sub.start()]
            rest = body[sub.end():]
            m1 = re.search(r"[（(]\s*1\s*[）)]", main)
            m2 = re.search(r"[（(]\s*2\s*[）)]", main[m1.end():]) if m1 else None
            if m1 and m2:
                base = main[:m1.start()].strip()
                seg1 = main[m1.end():m1.end() + m2.start()]
                seg2 = main[m1.end() + m2.end():]
                am = ANALYSIS_RE.search(rest)
                analysis = (rest[am.end():] if am else rest).strip()
                analysis = re.sub(r"\n{3,}", "\n\n", analysis)
                for seg, ans_letter, part in ((seg1, sub.group(1).upper(), 1),
                                              (seg2, sub.group(2).upper(), 2)):
                    _, opts, _ = parse_options(seg)
                    add_question(join_cn(mark_blank(base, part).split("\n")),
                                 opts, ans_letter, analysis)
                current = None
                return
        answer, ans_pos, end_pos = None, None, None
        m = ANSWER_RE.search(body)
        if m:
            answer, ans_pos, end_pos = m.group(1).upper(), m.start(), m.end()
        else:
            m2 = ANSWER_FALLBACK_RE.search(body)
            if m2:
                answer, ans_pos, end_pos = m2.group(1).upper(), m2.start(), m2.end()
                current["answer_fallback"] = True
        if ans_pos is None:
            stem_part, analysis = body, ""
        else:
            stem_part = body[:ans_pos]
            rest = body[end_pos:]
            am = ANALYSIS_RE.search(rest)
            analysis = (rest[am.end():] if am else rest).strip()
        stem, options, _ = parse_options(stem_part)
        stem = re.sub(r"\s*\n\s*", "", stem).strip()
        analysis = re.sub(r"\n{3,}", "\n\n", analysis).strip()
        stem = clean_line(stem)
        options = {key: clean_line(value) for key, value in options.items()}
        analysis = clean_line(analysis)
        add_question(stem, options, answer, analysis)
        current = None

    for page_no, text in lines:
        cm = CHAPTER_RE.match(text)
        if cm:
            finish_q()
            chapter_no = int(cm.group(1))
            title = cm.group(2).strip().rstrip(".．⋯· ")
            if chapter_no not in chapters or len(title) > len(chapters[chapter_no]):
                chapters[chapter_no] = title
            chapter_title = chapters.get(chapter_no, title)
            section, section_title = "", ""
            continue
        sm = SECTION_RE.match(text)
        if sm and chapter_no and int(sm.group(1)) == chapter_no and len(text) < 40 \
                and not text.endswith("（）。") and "（）" not in text:
            finish_q()
            section = f"{sm.group(1)}.{sm.group(2)}"
            section_title = sm.group(3).strip().rstrip(".．⋯· ")
            continue
        qm = QUESTION_RE.match(text)
        if qm:
            finish_q()
            current = {
                "number": int(qm.group(1)),
                "source": clean_source(qm.group(2)),
                "chapter": chapter_no,
                "chapter_title": chapter_title,
                "section": section,
                "section_title": section_title,
                "page": page_no,
                "body": [],
            }
            continue
        if current is not None:
            current["body"].append(text)
    finish_q()

    chapters_out = []
    for no in sorted(chapters):
        cnt = sum(1 for q in questions if q["chapter"] == no)
        chapters_out.append({"number": no, "title": chapters[no], "question_count": cnt})
    data = {"chapters": chapters_out, "questions": questions}
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)

    # ---- report
    with open(OUT_REPORT, "w", encoding="utf-8") as fh:
        fh.write(f"questions: {len(questions)}\n")
        fh.write(f"chapters: {len(chapters)}\n\n")
        for c in chapters_out:
            fh.write(f"ch{c['number']:>2} {c['title']}: {c['question_count']}\n")
        from collections import Counter
        fh.write("\nanswer distribution:\n")
        for k, v in sorted(Counter(q["answer"] for q in questions).items(), key=lambda x: str(x[0])):
            fh.write(f"  {k}: {v}\n")
        fh.write(f"\nflagged: {len(flags)}\n")
        for f in flags:
            fh.write(f"  id={f[0]} page={f[1]} {f[2]} | {f[3]} | opts={list(f[4])} ans={f[5]}\n")
    print(f"wrote {len(questions)} questions, {len(flags)} flagged -> {OUT_JSON}")


if __name__ == "__main__":
    main()
