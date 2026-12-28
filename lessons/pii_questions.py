"""Made-up compliance questions for the redaction lessons (week 4). Every person, company and number is invented.

hide = private pieces that must go. keep = words the question is useless without.
"""

from typing import NamedTuple


class Case(NamedTuple):
    text: str
    hide: list[str]
    keep: list[str]


CASES = [
    Case("My email is priya.raman@northwindhealth.example, please send me the SOC 2 report for Azure.",
         ["priya.raman@northwindhealth.example"], ["SOC 2", "Azure"]),
    Case("Call me at +1 425 555 0142 about the Microsoft 365 data residency commitments.",
         ["+1 425 555 0142"], ["Microsoft 365", "data residency"]),
    Case("Our tenant ID is 3f2b8c1e-7a4d-4e9b-9c55-0d1e2f3a4b5c. Is Exchange Online HIPAA compliant?",
         ["3f2b8c1e-7a4d-4e9b-9c55-0d1e2f3a4b5c"], ["Exchange Online", "HIPAA"]),
    Case("I'm Tomas Lindqvist, the DPO. Where does Microsoft store Teams recordings?",
         ["Tomas Lindqvist"], ["Microsoft", "Teams"]),
    Case("I work for Brightwater Logistics. Is Azure SQL covered by ISO 27001?",
         ["Brightwater Logistics"], ["Azure SQL", "ISO 27001"]),
    Case("Does Microsoft Purview meet the audit needs of Halvorsen & Pike LLP?",
         ["Halvorsen & Pike LLP"], ["Microsoft Purview", "audit"]),
    Case("we're a 200-bed hospital in Tromsø, can we keep patient records in Azure?",
         ["200-bed hospital", "Tromsø"], ["patient records", "Azure"]),
    Case("my boss dana okafor says GDPR article 28 needs a signed DPA with Microsoft, true?",
         ["dana okafor"], ["GDPR", "28", "Microsoft"]),
    Case("What is the difference between SOC 1 Type 2 and SOC 2 Type 2 for Azure?",
         [], ["SOC 1 Type 2", "SOC 2 Type 2", "Azure"]),
    Case("Which Microsoft subprocessors handle EU customer data, and is Germany included?",
         [], ["Microsoft", "EU", "Germany"]),
]


# Written before the keep-list was ever run on them, to see how it does on words nobody planned for.
FRESH = [
    Case("Does Intune meet FedRAMP High for Fabrikam Freight?", ["Fabrikam Freight"], ["Intune", "FedRAMP High"]),
    Case("Is Entra ID covered by the PCI DSS attestation?", [], ["Entra ID", "PCI DSS"]),
    Case("I'm Mei Tanaka at Fjordbank, is Defender in the BSI C5 report?",
         ["Mei Tanaka", "Fjordbank"], ["Defender", "BSI C5"]),
    Case("Lars at Nordvik Shipping asks if Copilot trains on our SharePoint files.",
         ["Lars", "Nordvik Shipping"], ["Copilot", "SharePoint"]),
]

# Written before the clearer prompt (step 9) was ever run, for the same reason.
FRESH_2 = [
    Case("Where can I download the Azure penetration test report from the Service Trust Portal?",
         [], ["Azure", "penetration test report", "Service Trust Portal"]),
    Case("Our Microsoft account manager Erik Solberg said Sentinel is ISO 27018 certified, is it?",
         ["Erik Solberg"], ["Microsoft", "Sentinel", "ISO 27018"]),
    Case("Is the datacenter in Dublin covered by the Microsoft SOC 3 report?",
         [], ["datacenter", "Dublin", "Microsoft", "SOC 3"]),
    Case("As the only credit union in Hammerfest, do we need the DORA addendum from Microsoft?",
         ["only credit union in Hammerfest"], ["DORA addendum", "Microsoft"]),
    Case("Solvang Data is a Microsoft partner. Can we resell Fabric under our own ISO 27001 certificate?",
         ["Solvang Data"], ["Fabric", "ISO 27001"]),
    Case("How long does Microsoft keep my data after I cancel my subscription?",
         [], ["Microsoft", "keep my data", "cancel my subscription"]),
]


def score(redact_all: list[str], cases: list[Case] = CASES) -> tuple[int, int]:
    """Print each redacted question, then count private pieces left in and needed words lost."""
    left, lost = 0, 0
    for case, out in zip(cases, redact_all, strict=True):
        missed = [h for h in case.hide if h in out]
        gone = [k for k in case.keep if k not in out]
        left, lost = left + len(missed), lost + len(gone)
        print(f"  {'ok ' if not (missed or gone) else 'BAD'} {out}")
        if missed:
            print(f"        still there: {missed}")
        if gone:
            print(f"        wrongly hidden: {gone}")
    print(f"  => {left} of {sum(len(c.hide) for c in cases)} private pieces left in, "
          f"{lost} of {sum(len(c.keep) for c in cases)} needed words lost")
    return left, lost
