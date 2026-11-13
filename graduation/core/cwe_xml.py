"""Version-checked official CWE XML fallback. Never extract archive paths to disk."""

from io import BytesIO
from zipfile import ZipFile

from defusedxml import ElementTree as ET


NS = {"c": "http://cwe.mitre.org/cwe-7"}


def parse_cwe_archive(raw, version, ids):
    with ZipFile(BytesIO(raw)) as archive:
        members = [entry for entry in archive.infolist() if entry.filename.endswith(".xml")]
        if len(members) != 1 or members[0].file_size > 64 * 1024 * 1024:
            raise ValueError("Expected one bounded CWE XML document")
        xml = archive.read(members[0])
    root = ET.fromstring(xml)
    if root.tag != "{" + NS["c"] + "}Weakness_Catalog" or root.get("Version") != version:
        raise ValueError("CWE XML namespace or release differs from pinned version")
    wanted = {str(i) for i in ids}
    records = []
    for weakness in root.findall("c:Weaknesses/c:Weakness", NS):
        if weakness.get("ID") not in wanted:
            continue
        description = weakness.find("c:Description", NS)
        if description is None or not weakness.get("Name") or not weakness.get("Status"):
            raise ValueError("CWE XML definition lacks required fields")
        records.append({"ID": weakness.get("ID"), "Name": weakness.get("Name"), "Status": weakness.get("Status"),
                        "Description": "".join(description.itertext()).strip(),
                        "RelatedWeaknesses": [{"CweID": r.attrib["CWE_ID"], "Nature": r.attrib["Nature"],
                                               "ViewID": r.attrib["View_ID"], "Ordinal": r.get("Ordinal")}
                                              for r in weakness.findall("c:Related_Weaknesses/c:Related_Weakness", NS)],
                        "RelatedAttackPatterns": [r.attrib["CAPEC_ID"] for r in weakness.findall("c:Related_Attack_Patterns/c:Related_Attack_Pattern", NS)]})
    if {r["ID"] for r in records} != wanted or len(records) != len(wanted):
        raise ValueError("Requested CWE definitions missing or duplicated in XML")
    return {"Weaknesses": records}, xml
