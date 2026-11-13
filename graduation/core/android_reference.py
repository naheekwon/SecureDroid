"""Extract exact method sections, not inferred permissions, from pinned Android HTML."""

import re
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from graduation.core.api_signatures import parse_api_signature


PARSER_VERSION = "android-method-sections-v1"


def normalized_anchor(value):
    return re.sub(r"\s+", "", unquote(value))


def extract_methods(raw, owner, signatures, provenance):
    soup = BeautifulSoup(raw, "html.parser")
    headers = {}
    for heading in soup.select("h3.api-name[id]"):
        headers.setdefault(normalized_anchor(heading["id"]), []).append(heading)
    results = []
    for signature in signatures:
        api = parse_api_signature(signature)
        if api.owner != owner:
            raise ValueError("Android reference owner differs from feature")
        anchor = f"{api.method}({','.join(api.parameter_types)})"
        found = headers.get(normalized_anchor(anchor), [])
        if len(found) != 1:
            raise ValueError("Android method anchor missing or ambiguous: " + anchor)
        section = found[0].parent
        declaration = section.select_one("pre.api-signature")
        if declaration is None or not section.get("data-version-added"):
            raise ValueError("Missing method declaration or introduction level")
        # Resolve linked Java types by their official reference paths before comparing return types.
        declaration = BeautifulSoup(str(declaration), "html.parser").pre
        for link in declaration.find_all("a", href=True):
            path = urlsplit(link["href"]).path
            if path.startswith("/reference/"):
                link.replace_with(path[len("/reference/"):].replace("/", "."))
        declared = " ".join(declaration.get_text(" ", strip=True).split())
        prefix = declared.split(api.method + " ", 1)[0].strip().split()
        if not prefix or prefix[-1] != api.return_type:
            raise ValueError("Android return type differs from feature: " + signature)
        permissions = []
        requirement_blocks = []
        # Restrict extraction to a dedicated Requires statement, not every permission link on the page.
        for paragraph in section.find_all("p"):
            direct = " ".join("\x00" if getattr(child, "name", None) == "br" else
                              str(child) if isinstance(child, str) else child.get_text(" ", strip=True)
                              for child in paragraph.contents if getattr(child, "name", None) not in {"p", "table"})
            for block in direct.split("\x00"):
                block = " ".join(block.split())
                if block.startswith("Requires "):
                    names = re.findall(r"Manifest\.permission\.([A-Z][A-Z0-9_]+)", block)
                    if names:
                        requirement_blocks.append(block)
                        permissions.extend("android.permission." + name for name in names)
        permissions = sorted(set(permissions))
        operator = "unresolved"
        if permissions and len(requirement_blocks) == 1:
            statement = requirement_blocks[0]
            # Only the simple disjunction/conjunction is normalized. Conditional prose remains unresolved.
            bare = re.sub(r"Manifest\.permission\.[A-Z0-9_]+", "P", statement)
            if re.fullmatch(r"Requires P(?: or P)+[.]?", bare):
                operator = "any_of"
            elif re.fullmatch(r"Requires P(?: and P)*[.]?", bare):
                operator = "all_of"
        body = section.get_text("\n", strip=True)
        results.append({"signature": signature, "owner": owner, "method": api.method,
                        "parameter_types": list(api.parameter_types), "return_type": api.return_type,
                        "anchor": anchor, "declaration": declared, "body": body,
                        "added_api": int(section["data-version-added"]),
                        "deprecated_api": int(section["data-version-deprecated"]) if section.get("data-version-deprecated") else None,
                        "permission_requirement": {"status": "explicit_statement" if permissions else "not_stated_in_method_section",
                                                   "permissions": permissions, "operator": operator, "statements": requirement_blocks},
                        "version_applicability": "app_OS_targetSDK_and_historical_contract_not_verified",
                        "binding_status": "owner_parameters_return_verified_against_reference",
                        "description_origin": "official_original", "parser_version": PARSER_VERSION,
                        "provenance": {**provenance, "url": provenance["url"] + "#" + anchor}})
    return results
