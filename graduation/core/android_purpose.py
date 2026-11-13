"""Extract source spans, not generated summaries, from pinned Android methods.

HTML is used only at index build time to separate deprecation notices from the
method contract. All returned quotations address the unchanged stored text.
"""
import hashlib
from collections import defaultdict
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

VERSION = 'android-purpose-2026-11-04-v3'
POLICY = {'version': VERSION, 'headings': 'whole_line_only',
          'deprecated': 'verified_html_notice_boundaries',
          'quote': 'first_contract_sentence_original_offsets',
          'missing': 'empty_no_generated_fallback'}

TABLE = re.compile(r'(?m)^[ \t]*(?:Parameters|Returns|Throws|See also:)[ \t]*$')
DEPRECATED = re.compile(r'This (?:method|constructor) was deprecated\s+in API level\s+\d+\.')


def quote(body, start, end, limit=65):
    while start < end and body[start].isspace():
        start += 1
    while end > start and body[end-1].isspace():
        end -= 1
    words = list(re.finditer(r'\S+', body[start:end]))
    stop = start + words[limit-1].end() if len(words) > limit else end
    return {'text': body[start:stop], 'start': start, 'end': stop, 'truncated': stop < end}


def sentence_end(body, start, end):
    # Java identifiers/URLs have no whitespace after the dot. Initials and
    # common abbreviations in prose are not sentence boundaries either.
    for match in re.finditer(r'[.!?](?=\s|$)', body[start:end]):
        stop = start + match.end()
        if re.search(r'\b(?:e\.g|i\.e|vs|Mr|Dr)\.$', body[start:stop]):
            continue
        return stop
    return end


def extract(body, structure=None):
    empty = quote(body, 0, 0)
    result = {'quote': empty, 'status': 'no_method_declaration', 'version': VERSION,
              'usage_notices': []}
    declaration = re.search(r'\b(?:public|protected)\b[^\(]*\(', body)
    if not declaration:
        return result
    start, level = declaration.end(), 1
    while start < len(body) and level:
        level += (body[start] == '(') - (body[start] == ')')
        start += 1
    if level:
        result['status'] = 'incomplete_declaration'
        return result
    table = TABLE.search(body, start)
    end = structure['description_end'] if structure else (table.start() if table else len(body))
    notices = structure['notices'] if structure else None
    notice = DEPRECATED.search(body, start, end)
    if notice and notices is None:
        # Do not guess where an unstructured replacement recommendation ends.
        result['status'] = 'deprecation_boundary_unavailable'
        return result
    for left, right in notices or []:
        result['usage_notices'].append(quote(body, left, right, 160))
        if not body[start:left].strip():
            start = right
        # An explicit current no-op/wrapper contract takes precedence over the
        # obsolete historical purpose that can follow the deprecation notice.
        for match in re.finditer(r'(?:This (?:method|constructor)|In Android|This is now)[\s\S]*?[.!?](?=\s|$)', body[left:right]):
            text = match.group()
            if re.search(r'\b(?:no-op|does nothing|now just a wrapper)\b', text):
                a, b = left + match.start(), left + match.end()
                # Exclude the boilerplate deprecation sentence if present.
                boilerplate = DEPRECATED.match(body, a, b)
                if not boilerplate:
                    result.update(quote=quote(body, a, b), status='current_contract_in_notice')
                    return result
    while start < end and body[start].isspace():
        start += 1
    # A permission-only tail is a constraint, not a recovered purpose.
    if start >= end or re.match(r'(?:Requires\b|This method requires\b|This method must be called\b)', body[start:end]):
        result['status'] = 'no_function_description'
        returned = structure.get('return_description') if structure else None
        if returned:
            a, b = returned
            result.update(quote=quote(body, a, sentence_end(body, a, b)),
                          status='return_value_description')
        return result
    result.update(quote=quote(body, start, sentence_end(body, start, end)), status='extracted')
    return result


def method_structure(apis, source_root):
    """Verify original HTML hashes and exact section text before using its DOM.

    Deprecated/empty sections need structural boundaries; parse each file once
    and discard its DOM immediately. Missing files leave a conservative empty
    purpose; a mismatched original fails the build rather than inventing text.
    """
    grouped = defaultdict(list)
    for signature, doc in apis.items():
        if doc['binding'] in {'owner_parameters_return_verified', 'documented_inherited_method'} and (
                DEPRECATED.search(doc['body']) or not extract(doc['body'])['quote']['text']):
            grouped[doc['provenance'].get('path', '')].append((signature, doc))
    boundaries = {}
    for relative, docs in grouped.items():
        if not relative or source_root is None:
            continue
        path = Path(source_root) / relative
        if not path.is_file():
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if any(d['provenance'].get('sha256') != digest for _, d in docs):
            raise ValueError('Android original checksum mismatch: ' + relative)
        soup = BeautifulSoup(raw, 'html.parser')
        source = raw.decode('utf-8')
        lines = source.splitlines(keepends=True)
        offsets = [0]
        for line in lines:
            offsets.append(offsets[-1] + len(line))
        headings = {unquote(h['id']): h for h in soup.select('h3.api-name[id]')}
        for signature, doc in docs:
            heading = headings.get(unquote(urlsplit(doc['url']).fragment))
            if heading is None:
                continue
            section = heading.parent
            if section.get_text('\n', strip=True) != doc['body']:
                raise ValueError('Android stored method text differs from original: ' + signature)
            spans = []
            for caution in section.select('.caution'):
                # Android HTML contains unclosed nested <p> elements. The
                # html.parser DOM can wrongly swallow the entire method into
                # .caution. Read to its explicit source closing </p>, then
                # validate that exact text against the retained method body.
                offset = offsets[caution.sourceline - 1] + caution.sourcepos
                close = re.search(r'</p\s*>', source[offset:], re.I)
                if not close:
                    continue
                text = BeautifulSoup(source[offset:offset+close.end()], 'html.parser').get_text('\n', strip=True)
                if not DEPRECATED.search(text):
                    continue
                start = doc['body'].find(text)
                if start < 0 or doc['body'].find(text, start + 1) >= 0:
                    raise ValueError('Ambiguous Android deprecation span: ' + signature)
                spans.append((start, start + len(text)))
            tables = []
            returned = None
            for table in section.select('table'):
                header = table.find('th')
                if header is None or header.get_text(strip=True) not in {'Parameters', 'Returns', 'Throws'}:
                    continue
                text = table.get_text('\n', strip=True)
                left = doc['body'].find(text)
                if left < 0:
                    raise ValueError('Android table text differs from original: ' + signature)
                tables.append(left)
                if header.get_text(strip=True) == 'Returns':
                    cells = table.select('td')
                    description = cells[1].get_text('\n', strip=True) if len(cells) > 1 else ''
                    if description:
                        a = doc['body'].find(description, left)
                        if a < 0:
                            raise ValueError('Android return description not in source: ' + signature)
                        returned = (a, a + len(description))
            if not DEPRECATED.search(doc['body']) or spans:
                boundaries[signature] = {'notices': spans, 'description_end': min(tables, default=len(doc['body'])),
                                         'return_description': returned}
    return boundaries
