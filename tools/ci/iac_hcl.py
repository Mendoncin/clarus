"""Lexical inspection of HCL block headers and attribute names.

The gate also runs OpenTofu's parser and validation. Here we distinguish code
tokens from comments, quoted templates (including nested interpolations), and
heredoc templates so formatting cannot conceal a forbidden construct.
"""

import re
import unicodedata

HEREDOC = re.compile(r"<<(-?)([^ \t\r\n]+)[ \t]*\r?\n")


def comment_end(source, position):
    if source.startswith("/*", position):
        end = source.find("*/", position + 2)
        if end < 0:
            raise ValueError("unterminated HCL block comment")
        return end + 2
    if source.startswith(("#", "//"), position):
        end = source.find("\n", position)
        return len(source) if end < 0 else end
    return None


def interpolation_end(source, position):
    depth = 1
    while position < len(source):
        end = comment_end(source, position)
        if end is not None:
            position = end
            continue
        if source[position] == '"':
            position = quoted_end(source, position)
            continue
        match = HEREDOC.match(source, position)
        if match:
            position = heredoc_end(source, match)
            continue
        if source[position] == "{":
            depth += 1
        elif source[position] == "}":
            depth -= 1
            if depth == 0:
                return position + 1
        position += 1
    raise ValueError("unterminated HCL template expression")


def template_end(source, position, delimiter=None):
    """Skip a quoted or heredoc template, respecting embedded HCL expressions."""
    while position < len(source):
        if delimiter is None and source[position] == '"':
            return position + 1
        if delimiter is not None and (position == 0 or source[position - 1] == "\n"):
            end = source.find("\n", position)
            end = len(source) if end < 0 else end
            line = source[position:end].rstrip("\r")
            if line.strip() == delimiter:
                return end
        if delimiter is None and source[position] == "\\":
            position += 2
        elif source.startswith(("$${", "%%{"), position):
            position += 3
        elif source.startswith(("${", "%{"), position):
            position = interpolation_end(source, position + 2)
        else:
            position += 1
    raise ValueError("unterminated HCL template")


def quoted_end(source, position):
    return template_end(source, position + 1)


def heredoc_end(source, match):
    return template_end(source, match.end(), match[2])


def identifier_character(character):
    return (
        character == "-"
        or character == "_"
        or character.isalnum()
        or (unicodedata.category(character) in {"Mn", "Mc", "Pc"})
    )


def tokens(source):
    position = 0
    while position < len(source):
        character = source[position]
        if character.isspace():
            if character == "\n":
                yield ("newline", "")
            position += 1
            continue
        end = comment_end(source, position)
        if end is not None:
            position = end
            continue
        if character == '"':
            position = quoted_end(source, position)
            yield ("label", "")
            continue
        match = HEREDOC.match(source, position)
        if match:
            position = heredoc_end(source, match)
            yield ("template", "")
            continue
        if identifier_character(character):
            end = position + 1
            while end < len(source) and identifier_character(source[end]):
                end += 1
            yield ("identifier", source[position:end])
            position = end
            continue
        if source.startswith("==", position):
            yield ("symbol", "==")
            position += 2
        else:
            yield ("symbol", character)
            position += 1


def after_newlines(stream, index):
    while index < len(stream) and stream[index][0] == "newline":
        index += 1
    return index


def expression_end(stream, index):
    """Skip an attribute expression, including nested object/list expressions."""
    closing = {"(": ")", "[": "]", "{": "}"}
    expected = []
    index = after_newlines(stream, index)
    while index < len(stream):
        kind, value = stream[index]
        if not expected and (kind == "newline" or (kind, value) == ("symbol", "}")):
            return index
        if kind == "symbol":
            if value in closing:
                expected.append(closing[value])
            elif expected and value == expected[-1]:
                expected.pop()
        index += 1
    return index


def forbidden_constructs(source):
    """Walk HCL body headers, skipping expressions and lexical template contents."""
    stream = list(tokens(source))
    findings = set()
    index = 0
    while index < len(stream):
        kind, name = stream[index]
        index += 1
        if kind != "identifier":
            continue
        header = after_newlines(stream, index)
        if header < len(stream) and stream[header] == ("symbol", "="):
            if name == "ignore_changes":
                findings.add("UNVERIFIABLE_BLOCK")
            index = expression_end(stream, header + 1)
            continue
        # Block labels may be quoted or identifiers. Comments were already
        # removed lexically, and legitimate attribute object keys were skipped.
        while header < len(stream) and stream[header][0] in {"label", "identifier"}:
            header = after_newlines(stream, header + 1)
        if header < len(stream) and stream[header] == ("symbol", "{"):
            if name in {"dynamic", "import", "removed", "moved"}:
                findings.add("UNVERIFIABLE_BLOCK")
            elif name == "provisioner":
                findings.add("PROVISIONER")
            index = header + 1
    return findings
