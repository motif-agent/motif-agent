"""Render the published code blocks without changing their text."""

import re
import tokenize
from html import escape, unescape
from io import StringIO
from keyword import iskeyword


CODE_BLOCK = re.compile(
    r'(<pre\b[^>]*\bdata-language="(python|bash|txt)"[^>]*><code>)(.*?)(</code></pre>)',
    re.DOTALL,
)
SHELL_TOKEN = re.compile(
    r"""(?P<string>"[^"\n]*"|'[^'\n]*')|(?P<comment>\#[^\n]*)|"""
    r"(?P<option>(?<![\w-])--?[a-zA-Z][\w-]*)|"
    r"(?P<command>^[ \t]*(?:source|python[\d.]*|uvicorn|curl|motif-agent)\b)",
    re.MULTILINE,
)
OUTPUT_TOKEN = re.compile(
    r"(?m)^(?P<success>release|confirmed)(?=\s|$)|"
    r"^(?P<failure>block|abstain|revise|human_review)(?=\s|$)|"
    r"(?P<reason>\bfailed:[\w.]+)"
)


def python_tokens(source):
    offsets = [0]
    for line in StringIO(source):
        offsets.append(offsets[-1] + len(line))

    previous = ""
    for token in tokenize.generate_tokens(StringIO(source).readline):
        kind = None
        if token.type in (tokenize.STRING, tokenize.FSTRING_START, tokenize.FSTRING_MIDDLE,
                          tokenize.FSTRING_END):
            kind = "string"
        elif token.type == tokenize.COMMENT:
            kind = "comment"
        elif token.type == tokenize.NUMBER or token.string in {"None", "True", "False"}:
            kind = "number"
        elif token.type == tokenize.NAME:
            if iskeyword(token.string):
                kind = "keyword"
            elif previous in {"def", "class", "@"} or token.string[:1].isupper():
                kind = "symbol"
        elif token.type == tokenize.OP and token.string in {"@", "->", "=", "|"}:
            kind = "option"
        if kind is not None:
            start = offsets[token.start[0] - 1] + token.start[1]
            end = offsets[token.end[0] - 1] + token.end[1]
            yield start, end, kind
        previous = token.string


def highlight(source, language):
    if language == "python":
        try:
            tokens = list(python_tokens(source))
        except (tokenize.TokenError, SyntaxError):
            # A displayed fragment can begin or end inside a Python statement.
            return escape(source)
    else:
        pattern = SHELL_TOKEN if language == "bash" else OUTPUT_TOKEN
        tokens = [(match.start(), match.end(), match.lastgroup) for match in pattern.finditer(source)]

    if language != "python":
        return render_tokens(source, tokens)

    # Each physical line can wrap independently while retaining its original text.
    lines = []
    line_start = 0
    token_index = 0
    for line in source.split("\n"):
        if not line and line_start == len(source):
            lines.append("")
            break
        line_end = line_start + len(line)
        prefix = line[:len(line) - len(line.lstrip(" \t"))]
        if prefix:
            indent = f'<span class="syntax-indent">{escape(prefix)}</span>'
        else:
            indent = ""
        spans = []
        while token_index < len(tokens):
            start, end, kind = tokens[token_index]
            if start >= line_end:
                break
            if end > line_start + len(prefix):
                spans.append((max(start - line_start, len(prefix)), min(end, line_end) - line_start, kind))
            if end > line_end:
                break
            token_index += 1

        rendered = render_tokens(line, spans, cursor=len(prefix))
        columns = len(prefix.expandtabs(4))
        lines.append(f'<span class="syntax-line" style="--syntax-indent:{columns}">{indent}{rendered}</span>')
        line_start = line_end + 1
    return "\n".join(lines)


def render_tokens(source, tokens, *, cursor=0):
    parts = []
    for start, end, kind in tokens:
        parts.append(escape(source[cursor:start]))
        parts.append(f'<span class="syntax-{kind}">{escape(source[start:end])}</span>')
        cursor = end
    parts.append(escape(source[cursor:]))
    return "".join(parts)


def highlight_blocks(body):
    def render(match):
        opening, language, source, closing = match.groups()
        return opening + highlight(unescape(source), language) + closing

    return CODE_BLOCK.sub(render, body)
