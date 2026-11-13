"""Resolve JVM feature signatures against published Android declarations, not names alone."""

import re
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from graduation.core.api_signatures import parse_api_signature


def without_generics(value):
    value = unquote(value)
    while re.search(r"<[^<>]*>", value):
        value = re.sub(r"<[^<>]*>", "", value)
    return value


def erased(value):
    """Java generic type arguments are absent from JVM descriptors; retain array dimensions."""
    value = without_generics(value)
    return re.sub(r"\s+", "", value).replace("$", ".").replace("...", "[]")


def reference_url(owner):
    return "https://developer.android.com/reference/" + owner.replace(".", "/").replace("$", ".")


def signature_key(signature):
    api = parse_api_signature(signature)
    return api.owner, api.method, api.parameter_types, api.return_type


def anchor_for(api):
    name = api.owner.rsplit(".", 1)[-1].split("$")[-1] if api.method == "<init>" else api.method
    return erased(f"{name}({','.join(api.parameter_types)})")


def parse_page(raw, url):
    soup = BeautifulSoup(raw, "html.parser")
    article = soup.select_one(".devsite-article-body")
    if not article:
        raise ValueError("Official reference body absent")
    own = {}
    for heading in article.select("h3.api-name[id]"):
        section = heading.parent
        pre = section.select_one("pre.api-signature")
        if not pre or not section.get("data-version-added"):
            continue
        declaration = BeautifulSoup(str(pre), "html.parser")
        for a in declaration.select("a[href]"):
            path = urlsplit(a["href"]).path
            if path.startswith("/reference/"):
                suffix = re.search(r'(?:\[\s*\])+$', a.get_text(strip=True))
                a.replace_with(path[11:].replace("/", ".") + (erased(suffix.group()) if suffix else ''))
        text = " ".join(declaration.get_text(" ", strip=True).split())
        key = erased(heading["id"])
        name = key.split("(")[0]
        prefix = re.split(re.escape(name) + r"\s*\(", text, maxsplit=1)[0]
        prefix = re.sub(r'\s*\[\s*\]', '[]', without_generics(prefix))
        return_type = erased(prefix.split()[-1]) if prefix.split() else ""
        # Full method text is retained, separately from Korean project summaries.
        own.setdefault(key, []).append({"anchor": heading["id"], "declaration": text,
            "return_type": return_type, "body": section.get_text("\n", strip=True),
            "added_api": section.get("data-version-added"),
            "deprecated_api": section.get("data-version-deprecated")})
    hierarchy = [urlsplit(a["href"]).path for a in article.select('.jd-inheritance-table a[href]')]
    inherited = {}
    for a in article.select('#inhmethods a[href]'):
        link = urlsplit(a["href"])
        if link.path.startswith('/reference/') and '(' in link.fragment and link.path in hierarchy:
            inherited.setdefault(erased(link.fragment), []).append({"url": "https://developer.android.com" + link.path,
                "anchor": unquote(link.fragment), "depth": hierarchy.index(link.path), "proof": a["href"]})
    intro = article.select_one('.jd-inheritance-table')
    description = ""
    if intro:
        for sibling in intro.next_siblings:
            if getattr(sibling, 'name', None) == 'p':
                description = sibling.get_text(' ', strip=True)
                if description: break
    return {"url": url, "methods": own, "inherited": inherited, "description": description}


def resolve(signature, pages):
    api = parse_api_signature(signature)
    owner_url = reference_url(api.owner)
    page = pages.get(owner_url)
    if not page:
        return None, "owner_document_unavailable"
    key = anchor_for(api)
    targets = [{"url": owner_url, "proof": None}] if key in page["methods"] else sorted(
        page["inherited"].get(key, []), key=lambda x: x['depth'], reverse=True)[:1]
    if not targets:
        return None, "overload_not_in_current_reference"
    target = targets[0]
    source = pages.get(target['url'])
    if not source:
        return None, "inherited_document_unavailable"
    declarations = source['methods'].get(key, [])
    verified = [m for m in declarations if api.method == '<init>' or m['return_type'] == erased(api.return_type)]
    if len(verified) != 1:
        return None, "return_or_overload_not_resolved"
    method = verified[0]
    return {**method, "signature": signature, "normalized_key": list(signature_key(signature)),
            "owner_url": owner_url, "source_url": target['url'], "url": target['url']+'#'+method['anchor'],
            "declared_owner": target['url'].split('/reference/')[1].replace('/', '.'),
            "inheritance_proof": target['proof'],
            "document_binding": "documented_inherited_method" if target['proof'] else "owner_parameters_return_verified"}, None
