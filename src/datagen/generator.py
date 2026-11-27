"""Generate source-of-wealth test cases whose answer key is known by construction.

Each case is built in three steps:
  1. Draw a fictional "world": client, employer (with a registry record), salary, savings, property sale
     and purchase, and for each claim a *variant* that decides its true status (e.g. income "match" vs
     "ird_lower", savings "match" vs "bank_lower", equity "covered" vs "gap_deposit").
  2. Render the client's documents (IRD notice, payslip, employer letter, bank statement, conveyancing
     documents) from the world, with several wording variants per line so no system can key on one phrase,
     and write the registry records the case needs.
  3. Write the answer key from the same world: status, the evidence spans that decide it, the registry id,
     and the numbers an arithmetic check must find.

Nothing here reads the development cases or any system's output. A case can be rebuilt from
(case_id, seed, variants), which is also how counterfactual twins are made: same seed, one variant flipped.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

GENERATOR_VERSION = "1.2"  # 1.1: one random stream per section (clean twins); 1.2: neutral packet tag

SURNAMES = ["CHAN", "WONG", "LEUNG", "HO", "LAU", "CHEUNG", "YEUNG", "TSANG", "KWOK", "NG", "FUNG", "LO", "TANG",
            "SIU", "YIP", "MAK", "CHOW", "POON", "KONG", "SZE", "LEE", "LAM", "TAM", "YUEN"]
INITIALS = "ABCDFGHJKLMPSTWY"
CO_A = ["Azure", "Golden", "Jade", "Pearl", "Summit", "Harbourfront", "Crestline", "Lion Rock", "Northpoint",
        "Evergreen", "Silverstone", "Redwood", "Bayside", "Peninsula", "Orchid", "Meridian", "Kingsway", "Ironbridge"]
CO_B = ["Analytics", "Logistics", "Capital Advisory", "Engineering", "Medical Group", "Trading", "Consulting",
        "Design Studio", "Software", "Property Services", "Biotech", "Marine Services", "Education", "Retail Holdings"]
ROLES = ["Senior Analyst", "Operations Manager", "Head of Sales", "Software Architect", "Finance Director",
         "Project Manager", "Clinical Specialist", "Partner", "Regional Manager", "Chief Engineer"]
ESTATES = [("Sea Breeze Gardens", "Tseung Kwan O", "NT"), ("Lotus Bay Court", "Tai Po", "NT"),
           ("Silver Mist Terrace", "Mid-Levels", "HK"), ("Crown Ridge Mansion", "Happy Valley", "HK"),
           ("Maple Grove Heights", "Ho Man Tin", "KLN"), ("Riverside Plaza", "Sha Tin", "NT"),
           ("Starlight Garden", "North Point", "HK"), ("Kowloon Harbour Towers", "Hung Hom", "KLN"),
           ("Palm Springs Villa", "Yuen Long", "NT"), ("Victoria Crest", "Kennedy Town", "HK"),
           ("Emerald Hill Court", "Kowloon Tong", "KLN"), ("Bauhinia Garden", "Tsuen Wan", "NT"),
           ("Phoenix Court", "Quarry Bay", "HK"), ("Cherry Blossom Estate", "Ma On Shan", "NT"),
           ("Grand Pacific Heights", "Tsim Sha Tsui", "KLN"), ("Lakeside Residence", "Tai Wai", "NT")]
BANKS = ["The Hongkong and Shanghai Banking Corporation Limited", "Standard Chartered Bank (Hong Kong) Limited",
         "Bank of China (Hong Kong) Limited", "Hang Seng Bank Limited", "The Bank of East Asia, Limited"]
# Directors and counterparties come from separate pools, so no related-party link (rule R7) appears by accident.
DIRECTORS = ["Mak Tsz Hin", "Yuen Ka Man", "Sze Wai Lok", "Poon Hiu Tung", "Tsang Chun Yin", "Lo Sin Ying",
             "Kong Wing Sze", "Fung Kai Ming", "Siu Pak Ho", "Chow Man Kei", "Tang Ho Yin", "Lee Sum Yuet"]
PEOPLE = ["Chan Siu Ming", "Wong Mei Ling", "Lau Ka Wai", "Cheung Wing Hong", "Ng Yuk Lan", "Ho Chi Keung",
          "Leung Pui Shan", "Tam Kwok Wah", "Yip Hoi Yan", "Kwok Lai Fong", "Au Yeung Ming", "Choi Wing Yan",
          "Hui Tsz Ching", "Kam Lok Yi", "Pang Chi Ho", "Shek Yee Man", "To Ka Lun", "Wan Hoi Ching"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
DEPOSIT_WORDING = ["Cashier's Order Deposit (Ref: CO-{n})", "Inward Telegraphic Transfer (Ref: TT{n})",
                   "Counter Cash Deposit (Branch {b})", "Cheque Deposit (Chq No. {n})"]


def hkd(x: float) -> str:
    return f"HKD {x:,.2f}"


def rnd(x: float, step: int = 1000) -> float:
    return float(round(x / step) * step)


@dataclass
class Doc:
    evidence_id: str
    doc_type: str
    title: str
    issue_date: str
    header: List[str]
    lines: List[Tuple[str, str, str]] = field(default_factory=list)  # (key, text, section label)
    fields: Dict[str, Any] = field(default_factory=dict)


class CaseBuilder:
    def __init__(self, case_id: str, seed: int, variants: Optional[Dict[str, Any]] = None, split: str = "eval",
                 rng_key: Optional[str] = None):
        self.case_id, self.seed, self.split = case_id, seed, split
        # Names, amounts and dates come from one random stream per section (base, employment, savings, sale,
        # purchase, closing), keyed by rng_key. A counterfactual twin reuses its original's key, so flipping
        # one variant changes only the facts of that section.
        self.rng_key = rng_key or case_id
        self.rng = self._r("ids")
        self.vrng = random.Random(f"{case_id}:{seed}:variants")
        self.variants = variants if variants is not None else self._draw_variants()
        self.docs: List[Doc] = []
        self.companies: List[Dict[str, Any]] = []
        self.properties: List[Dict[str, Any]] = []
        self.claims: List[Dict[str, Any]] = []
        self.gold: List[Dict[str, Any]] = []
        self.notes: List[str] = []

    def _r(self, section: str) -> random.Random:
        return random.Random(f"{self.rng_key}:{self.seed}:{section}")

    # ------------------------------------------------------------------ variants (what is true)
    def _draw_variants(self) -> Dict[str, Any]:
        r = self.vrng
        bad = lambda p=0.5: r.random() < p  # noqa: E731
        v: Dict[str, Any] = {"employment": "fake_employer" if bad(0.2) else "ok"}
        if v["employment"] == "ok":
            v["income"] = "ird_lower" if bad(0.45) else "match"
            v["bonus"] = r.choice([None, "pending", "pending", "credited"])
            v["savings"] = (("bank_lower" if bad() else "match") if r.random() < 0.6 else None)
        v["sale"] = r.choice(["ok", "not_on_title", "docs_missing"]) if r.random() < 0.55 else None
        v["purchase"] = "ok" if r.random() < 0.5 else None
        if v["purchase"]:
            v["equity"] = "gap_deposit" if bad() else "covered"
        return v

    # ------------------------------------------------------------------ helpers
    def _doc(self, doc_type: str, title: str, issue_date: str, header: List[str]) -> Doc:
        d = Doc(f"DOC{len(self.docs) + 1}_{doc_type.upper()}", doc_type, title, issue_date, header)
        self.docs.append(d)
        return d

    @staticmethod
    def _span(doc: Doc, key: str) -> str:
        """Placeholder for a span; turned into DOCn_Sm in _render once every document is final."""
        return f"@{doc.evidence_id}|{key}"

    def _claim(self, source_type: str, entities: List[str], period: str, event: str, amount: Optional[float],
               status: str, spans: List[str], evidence: List[str], alt: Optional[List[str]] = None,
               numeric: bool = False, observed: Optional[float] = None, missing: Optional[str] = None,
               note: str = "") -> None:
        cid = f"{self.case_id}_C{len(self.claims) + 1}"
        c = {"claim_id": cid, "case_id": self.case_id, "source_type": source_type, "persons_entities": entities,
             "time_period": period, "currency": "HKD", "amount": amount, "asserted_event": event}
        self.claims.append(c)
        self.gold.append({"claim_id": cid, "case_id": self.case_id, "gold_claim": c, "gold_status": status,
                          "supporting_or_conflicting_evidence_ids": evidence,
                          "supporting_or_conflicting_span_ids": spans, "agreed_alternative_span_ids": alt or spans[:1],
                          "required_missing_evidence": missing, "requires_numeric_check": numeric,
                          "expected_numeric_value": amount if numeric else None,
                          "observed_document_numeric_value": observed if numeric else None,
                          "numeric_tolerance_pct": 5.0, "annotator_1_status": status, "annotator_2_status": status,
                          "adjudication_notes": note})

    def _unique_cr(self, used: set) -> str:
        while True:
            cr = f"CR-{self.rng.randint(4000000, 9899999)}"
            if cr not in used:
                used.add(cr)
                return cr

    # ------------------------------------------------------------------ build
    def build(self, used_ids: set) -> Dict[str, Any]:
        r, v = self._r("base"), self.variants
        client = f"{r.choice(SURNAMES)}_{r.choice(INITIALS)}_{r.choice(INITIALS)}"
        client_id = f"CLIENT_{self.rng_key}"
        employer = f"{r.choice(CO_A)} {r.choice(CO_B)} Limited"
        while employer in used_ids:  # company names are unique in a registry
            employer = f"{r.choice(CO_A)} {r.choice(CO_B)} Limited"
        used_ids.add(employer)
        cr = self._unique_cr(used_ids)
        role = r.choice(ROLES)
        start_y, start_m = r.randint(2012, 2021), r.randint(1, 12)
        salary = rnd(r.uniform(720_000, 3_600_000), 12_000)
        tax = rnd(salary * r.uniform(0.11, 0.155), 100)
        bank_name = r.choice(BANKS)
        decl: List[str] = []
        bank = self._doc("bank_statement", f"{bank_name.split(' (')[0].split(',')[0]} Personal Account Statement (2025)",
                         "2025-09-30", [f"{bank_name.upper()} — STATEMENT OF ACCOUNT",
                                        f"Account Holder: {client} | Account No.: [MASKED_ACCT_{self.rng_key[-3:]}]"])
        balance = 0.0

        # ---- employment ------------------------------------------------------------------------
        r = self._r("employment")
        if v["employment"] == "fake_employer":
            inc_y = r.randint(max(start_y + 2, 2019), 2024)
            self.companies.append({"cr_number": cr, "company_name_en": employer, "company_name_zh": "",
                                   "incorporation_date": f"{inc_y}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}",
                                   "company_status": r.choice(["Live", "Dissolved (Striking Off)"]),
                                   "company_type": "Private company limited by shares",
                                   "registered_office": f"Room {r.randint(101, 2808)}, {r.choice(ESTATES)[1]} Commercial Centre, Hong Kong",
                                   "business_nature": "General trading", "directors": [r.choice(DIRECTORS)], "filing_anomalies": []})
            end_y = min(start_y + r.randint(2, 4), 2024)
            letter = self._doc("employment_contract", f"Employment Reference Letter — {employer}", f"{end_y + 1}-01-15",
                               [f"{employer.upper()} ({cr})", f"Date: 15 January {end_y + 1}", "TO WHOM IT MAY CONCERN"])
            letter.lines.append(("tenure", f"This is to certify that {client} was employed as {role} from 1 {MONTHS[start_m - 1]} "
                                           f"{start_y} to 31 December {end_y} at an annual remuneration of {hkd(salary)}.",
                                 "Employment Assertion"))
            letter.fields = {"company_name": employer, "cr_number": cr, "claimed_start_date": f"{start_y}-{start_m:02d}-01",
                             "claimed_annual_salary_hkd": salary}
            self._claim("employment", [client, employer], f"{start_y}-{start_m:02d} to {end_y}-12",
                        f"Employed as {role} at {employer} from {MONTHS[start_m - 1]} {start_y} to December {end_y}, "
                        f"earning {hkd(salary)} per year", salary, "potential_red_flag",
                        [self._span(letter, "tenure")], [f"MOCK_COMPANY_REGISTRY:{cr}", letter.evidence_id],
                        note=f"Registry: {employer} was incorporated in {inc_y}, after the claimed start ({start_y}).")
            decl.append(f"From {MONTHS[start_m - 1]} {start_y} to December {end_y} I worked as {role} at {employer}, "
                        f"earning {hkd(salary)} a year.")
            self.notes.append("employment: employer incorporated after the claimed start (registry conflict)")
        else:
            inc = f"{start_y - r.randint(2, 15)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}"
            self.companies.append({"cr_number": cr, "company_name_en": employer, "company_name_zh": "", "incorporation_date": inc,
                                   "company_status": "Live", "company_type": "Private company limited by shares",
                                   "registered_office": f"{r.randint(5, 40)}/F, {r.choice(ESTATES)[1]} Tower, Hong Kong",
                                   "business_nature": r.choice(CO_B), "directors": r.sample(DIRECTORS, 2), "filing_anomalies": []})
            ird_income = salary if v["income"] == "match" else rnd(salary * r.uniform(0.38, 0.72), 1000)
            if v["income"] == "match":
                ird_income = rnd(salary * r.uniform(0.985, 1.015), 100)
            ird = self._doc("tax_assessment", "HK Inland Revenue Department Salaries Tax Assessment 2024/25 (IRC 6401)",
                            "2025-07-21", ["INLAND REVENUE DEPARTMENT HONG KONG",
                                           "NOTICE OF ASSESSMENT FOR SALARIES TAX — YEAR OF ASSESSMENT 2024/25",
                                           f"Assessed Taxpayer: {client} (HKID: [MASKED_ID])"])
            ird.lines.append(("employer", f"Principal Employer: {employer} ({cr})\nPeriod of Employment: 01/04/2024 to 31/03/2025",
                              "Employer & Period"))
            ird.lines.append(("income", r.choice(["Total Assessable Income (as reported by employer on IR56B): {x}",
                                                  "Assessable Income from Employment: {x}",
                                                  "Net Assessable Salaries Income: {x}"]).format(x=hkd(ird_income))
                              + f"\nSalaries Tax Payable: {hkd(tax)}", "Assessable Income"))
            ird.fields = {"employer": employer, "cr_number": cr, "tax_year": "2024/25",
                          "ird_assessable_income_hkd": ird_income, "tax_payable_hkd": tax}
            payslip = None
            if v["income"] == "ird_lower" or r.random() < 0.4:
                payslip = self._doc("payslip", f"Employer Monthly Payslip — {employer} (March 2025)", "2025-03-31",
                                    [f"{employer.upper()} ({cr})", "MONTHLY PAYSLIP — MARCH 2025",
                                     f"Employee Name: {client} | Position: {role}"])
                payslip.lines.append(("ytd", f"Basic Monthly Salary: {hkd(salary / 12)}\nYear-to-Date Gross Salary "
                                             f"(Apr 2024 - Mar 2025): {hkd(salary)}", "Salary Breakdown"))
                payslip.fields = {"employer": employer, "monthly_gross_hkd": round(salary / 12, 2), "ytd_gross_hkd": salary}
            self._claim("employment", [client, employer], f"{start_y}-{start_m:02d} to 2025-03",
                        f"Employed as {role} at {employer} since {MONTHS[start_m - 1]} {start_y}", None, "supported",
                        [self._span(ird, "employer")], [ird.evidence_id, f"MOCK_COMPANY_REGISTRY:{cr}"],
                        note=f"Registry: incorporated {inc}, live; IRD notice names the employer.")
            if v["income"] == "match":
                self._claim("employment", [client, employer], "2024-04 to 2025-03",
                            f"Annual employment income of {hkd(salary)} for the 2024/25 tax year", salary, "supported",
                            [self._span(ird, "income")], [ird.evidence_id], numeric=True, observed=ird_income,
                            note="IRD assessable income within 5% of the declared salary.")
            else:
                spans = [self._span(ird, "income")] + ([self._span(payslip, "ytd")] if payslip else [])
                self._claim("employment", [client, employer], "2024-04 to 2025-03",
                            f"Annual employment income of {hkd(salary)} for the 2024/25 tax year", salary,
                            "potential_red_flag", spans, [ird.evidence_id] + ([payslip.evidence_id] if payslip else []),
                            alt=[self._span(ird, "income")], numeric=True, observed=ird_income,
                            note=f"IRD reports {hkd(ird_income)}, {abs(ird_income - salary) / salary:.0%} below the declared salary.")
            decl.append(f"I have worked as {role} at {employer} since {MONTHS[start_m - 1]} {start_y}; my income for "
                        f"2024/25 was {hkd(salary)}.")
            # payroll credits on the bank statement (net monthly pay)
            for k, m in enumerate(r.sample(range(1, 9), 2)):
                bank.lines.append((f"payroll{k}", f"{28:02d}/{m:02d}/2025 Payroll Credit — {employer}: +{hkd(rnd((salary - tax) / 12, 10))}",
                                   "Payroll Credit"))
            if v.get("bonus"):
                bonus = rnd(salary * r.uniform(0.15, 0.4), 1000)
                bm = r.randint(1, 3)
                if v["bonus"] == "pending":
                    ird.lines.append(("bonus_note", r.choice([
                        "Note: Supplemental bonus filing pending employer IR56B amendment.",
                        "Remark: Discretionary bonus for the year not included; employer amendment outstanding."]),
                        "Assessment Notes"))
                    self._claim("employment", [client, employer], f"2025-{bm:02d}",
                                f"Discretionary performance bonus of {hkd(bonus)} received in {MONTHS[bm - 1]} 2025 from {employer}",
                                bonus, "unresolved", [self._span(ird, "bonus_note")], [ird.evidence_id],
                                missing="IR56B bonus filing, payslip or bank credit evidencing the bonus",
                                note="No document evidences receipt of the bonus; the IRD notice says the filing is pending.")
                else:
                    bank.lines.append(("bonus", f"{r.randint(10, 28)}/{bm:02d}/2025 Bonus Payment — {employer}: +{hkd(bonus)}",
                                       "Bonus Credit"))
                    self._claim("employment", [client, employer], f"2025-{bm:02d}",
                                f"Discretionary performance bonus of {hkd(bonus)} received in {MONTHS[bm - 1]} 2025 from {employer}",
                                bonus, "supported", [self._span(bank, "bonus")], [bank.evidence_id],
                                note="Bank statement shows the bonus credit from the employer.")
                decl.append(f"In {MONTHS[bm - 1]} 2025 I received a bonus of {hkd(bonus)}.")

        # ---- savings ---------------------------------------------------------------------------
        r = self._r("savings")
        savings_bank = None
        if v.get("savings"):
            years = 2025.5 - (start_y + (start_m - 1) / 12)
            claimed = rnd((salary - tax) * years * r.uniform(0.2, 0.42), 10_000)
            savings_bank = claimed if v["savings"] == "match" else rnd(claimed * r.uniform(0.35, 0.7), 10_000)
            if v["savings"] == "match":
                savings_bank = rnd(claimed * r.uniform(0.99, 1.01), 1000)
            self._claim("employment", [client], f"{start_y}-{start_m:02d} to 2025-06",
                        f"Accumulated {hkd(claimed)} in personal salary savings since {start_y}", claimed,
                        "supported" if v["savings"] == "match" else "potential_red_flag", [self._span(bank, "opening")],
                        [bank.evidence_id], numeric=True, observed=savings_bank,
                        note=("Bank savings balance matches the claim." if v["savings"] == "match" else
                              f"Bank shows {hkd(savings_bank)} of salary savings, below the claimed {hkd(claimed)}."))
            decl.append(f"Over my career I have saved {hkd(claimed)} from my salary.")
        if v.get("savings") or v.get("purchase"):
            if savings_bank is None:
                savings_bank = rnd(r.uniform(300_000, 2_500_000), 10_000)
            bank.lines.insert(0, ("opening", f"01/01/2025 Opening Balance (Accumulated Salary Savings): {hkd(savings_bank)}",
                                  "Opening Savings"))
            bank.fields["opening_salary_savings_hkd"] = savings_bank
            balance = savings_bank

        # ---- property sale ---------------------------------------------------------------------
        r = self._r("sale")
        net = 0.0
        sale_info = None
        sale_estate = None
        if v.get("sale"):
            est, dist, reg = r.choice(ESTATES)
            sale_estate = est  # remembered whatever the sale variant, so the purchased flat never depends on it
            addr = f"Flat {r.choice('ABCDEFGH')}, {r.randint(3, 45)}/F, Tower {r.randint(1, 6)}, {est}, {dist}"
            pid = f"PR-{reg}-{r.randint(1000, 9899)}"
            while pid in used_ids:
                pid = f"PR-{reg}-{r.randint(1000, 9899)}"
            used_ids.add(pid)
            gross = rnd(r.uniform(4_000_000, 12_000_000), 10_000)
            redeemed = rnd(gross * r.uniform(0.2, 0.55), 10_000)
            net = gross - redeemed
            sy, sm = 2024, r.randint(1, 12)
            buyer = r.choice(PEOPLE)
            if v["sale"] == "ok":
                self.properties.append({"property_id": pid, "lot_number": f"TL {r.randint(100, 999)}", "address": addr,
                                        "current_registered_owner": buyer, "acquisition_date": f"{sy}-{sm:02d}-15",
                                        "acquisition_price_hkd": gross, "previous_owner": client_id,
                                        "mortgage_lender": None, "mortgage_principal_hkd": None,
                                        "sale_date": f"{sy}-{sm:02d}-15", "sale_price_hkd": gross, "encumbrances": []})
                sdoc = self._doc("property_assignment", f"Solicitor Completion Statement — Sale of {addr.split(',')[3].strip()}",
                                 f"{sy}-{sm:02d}-15", ["COMPLETION STATEMENT (SALE)", f"Vendor: {client}", f"Purchaser: {buyer}"])
                sdoc.lines.append(("price", f"Property: {addr} ({pid})\nConsideration: {hkd(gross)}", "Sale Price"))
                sdoc.lines.append(("net", f"Mortgage Redemption ({r.choice(BANKS)}): -{hkd(redeemed)}\n"
                                          f"Net Sale Proceeds to Vendor: {hkd(net)}", "Net Proceeds"))
                sdoc.fields = {"property_id": pid, "gross_sale_price_hkd": gross, "redeemed_mortgage_hkd": redeemed,
                               "net_proceeds_hkd": net}
                bank.lines.append(("sale_credit", f"20/01/2025 CHATS Credit — Solicitors Client Account (Sale of {est}): +{hkd(net)}",
                                   "Sale Proceeds Credit"))
                bank.fields["sale_proceeds_credit_hkd"] = net
                balance += net
                self._claim("property_sale", [client], f"{sy}-{sm:02d}",
                            f"Sale of {addr} in {MONTHS[sm - 1]} {sy} for {hkd(gross)}", gross, "supported",
                            [self._span(sdoc, "price")], [sdoc.evidence_id, f"MOCK_LAND_REGISTRY:{pid}"], numeric=True,
                            observed=gross, note="Client is the previous owner on the land registry; price matches.")
                sale_info = (est, net)
            elif v["sale"] == "docs_missing":
                self.properties.append({"property_id": pid, "lot_number": f"TL {r.randint(100, 999)}", "address": addr,
                                        "current_registered_owner": buyer, "acquisition_date": f"{sy}-{sm:02d}-15",
                                        "acquisition_price_hkd": gross, "previous_owner": client_id,
                                        "mortgage_lender": None, "mortgage_principal_hkd": None,
                                        "sale_date": f"{sy}-{sm:02d}-15", "sale_price_hkd": gross, "encumbrances": []})
                bank.lines.append(("sale_note", r.choice([
                    "Note: Sale proceeds expected from solicitors' client account; not yet received in this period.",
                    "Remark: No completion monies received in this statement period."]), "Statement Note"))
                self._claim("property_sale", [client], f"{sy}-{sm:02d}",
                            f"Sale of {addr} in {MONTHS[sm - 1]} {sy} for {hkd(gross)}, with the net proceeds paid to my account",
                            gross, "unresolved", [self._span(bank, "sale_note")], [bank.evidence_id, f"MOCK_LAND_REGISTRY:{pid}"],
                            missing="Solicitor completion statement for the sale and the bank credit of the net sale proceeds",
                            note="Land registry confirms the client sold the flat, but no completion statement or "
                                 "proceeds credit has been provided.")
            else:
                owner = r.choice(PEOPLE)
                self.properties.append({"property_id": pid, "lot_number": f"TL {r.randint(100, 999)}", "address": addr,
                                        "current_registered_owner": owner, "acquisition_date": f"{r.randint(2010, 2020)}-06-30",
                                        "acquisition_price_hkd": rnd(gross * 0.8, 10_000), "previous_owner": r.choice(PEOPLE),
                                        "mortgage_lender": None, "mortgage_principal_hkd": None,
                                        "sale_date": None, "sale_price_hkd": None, "encumbrances": []})
                asp = self._doc("provisional_asp", f"Provisional Agreement for Sale and Purchase — {est}",
                                f"{sy}-{sm:02d}-01", ["PROVISIONAL AGREEMENT FOR SALE AND PURCHASE", f"Vendor: {client}",
                                                      f"Purchaser: {buyer}"])
                asp.lines.append(("price", f"Property: {addr} ({pid})\nPrice: {hkd(gross)}", "Agreed Price"))
                asp.fields = {"property_id": pid, "gross_sale_price_hkd": gross}
                bank.lines.append(("no_sale", "Note: No property sale proceeds or solicitor transfers recorded in the period.",
                                   "Statement Note"))
                self._claim("property_sale", [client], f"{sy}-{sm:02d}",
                            f"Sale of {addr} in {MONTHS[sm - 1]} {sy} for {hkd(gross)}", gross, "potential_red_flag",
                            [self._span(asp, "price"), self._span(bank, "no_sale")],
                            [f"MOCK_LAND_REGISTRY:{pid}", asp.evidence_id], alt=[self._span(bank, "no_sale")],
                            note=f"Land registry shows {owner} as owner; the client never appears on the title.")
            decl.append(f"In {MONTHS[sm - 1]} {sy} I sold my flat at {addr} for {hkd(gross)}.")

        # ---- purchase and equity -------------------------------------------------------------
        r = self._r("purchase")
        if v.get("purchase"):
            est, dist, reg = r.choice([e for e in ESTATES if e[0] != sale_estate])
            addr = f"Flat {r.choice('ABCDEFGH')}, {r.randint(3, 45)}/F, Tower {r.randint(1, 6)}, {est}, {dist}"
            pid = f"PR-{reg}-{r.randint(1000, 9899)}"
            while pid in used_ids:
                pid = f"PR-{reg}-{r.randint(1000, 9899)}"
            used_ids.add(pid)
            lender = r.choice(BANKS)
            sources = ("salary savings" if not sale_info or sale_info is None else
                       r.choice(["salary savings and the sale proceeds", "salary savings and the sale proceeds"]))
            available = savings_bank + (sale_info[1] if sale_info else 0.0)
            if v["equity"] == "covered":
                equity = rnd(available * r.uniform(0.97, 1.0), 10_000)
            else:
                equity = rnd(available * r.uniform(1.6, 3.2), 10_000)
            price = rnd(equity / r.uniform(0.3, 0.5), 10_000)
            mortgage = price - equity
            self.properties.append({"property_id": pid, "lot_number": f"IL {r.randint(1000, 9999)}", "address": addr,
                                    "current_registered_owner": client_id, "acquisition_date": "2025-08-15",
                                    "acquisition_price_hkd": price, "previous_owner": r.choice(PEOPLE),
                                    "mortgage_lender": lender, "mortgage_principal_hkd": mortgage,
                                    "sale_date": None, "sale_price_hkd": None,
                                    "encumbrances": [f"Legal Charge in favour of {lender} dated 2025-08-15"]})
            pdoc = self._doc("property_assignment", f"Assignment & Mortgage — {addr.split(',')[3].strip()}", "2025-08-15",
                             ["MEMORANDUM OF ASSIGNMENT", f"Purchaser: {client}"])
            pdoc.lines.append(("price", f"Property: {addr} ({pid})\nCompletion Date: 15 August 2025\n"
                                        f"Consideration (Purchase Price): {hkd(price)}", "Purchase Details"))
            pdoc.lines.append(("finance", f"First Legal Charge ({lender}): {hkd(mortgage)}\n"
                                          f"Purchaser Equity Paid at Completion: {hkd(equity)}", "Financing & Equity"))
            pdoc.fields = {"property_id": pid, "purchase_date": "2025-08-15", "purchase_price_hkd": price,
                           "mortgage_principal_hkd": mortgage, "equity_paid_hkd": equity}
            if v["equity"] == "gap_deposit":
                gap = equity - available
                dep = rnd(gap * r.uniform(1.0, 1.08), 10_000)
                wording = r.choice(DEPOSIT_WORDING).format(n=r.randint(10000, 99999), b=r.choice(["Central", "Mong Kok", "Sha Tin"]))
                bank.lines.append(("deposit", f"02/08/2025 {wording}: +{hkd(dep)}", "Deposit"))
                balance += dep
            bank.lines.append(("equity_debit", f"15/08/2025 CHATS Debit — Solicitors Completion Account ({est} Equity): -{hkd(equity)}",
                               "Equity Debit"))
            balance -= equity
            self._claim("property_purchase", [client, lender], "2025-08-15",
                        f"Purchase of {addr} for {hkd(price)} with a {hkd(mortgage)} mortgage from {lender}", price,
                        "supported", [self._span(pdoc, "price"), self._span(pdoc, "finance")],
                        [pdoc.evidence_id, f"MOCK_LAND_REGISTRY:{pid}"], alt=[self._span(pdoc, "price")], numeric=True,
                        observed=price, note="Price and mortgage match the assignment and the land registry.")
            obs = available
            if v["equity"] == "covered":
                self._claim("property_purchase", [client], "2025-08-15",
                            f"Equity down payment of {hkd(equity)} for {est} funded from {sources}", equity, "supported",
                            [self._span(bank, "opening"), self._span(bank, "equity_debit")], [bank.evidence_id],
                            alt=[self._span(bank, "opening")],
                            numeric=True, observed=obs, note="Verified savings (and sale proceeds) cover the equity.")
            else:
                self._claim("property_purchase", [client], "2025-08-15",
                            f"Equity down payment of {hkd(equity)} for {est} funded from {sources}", equity,
                            "potential_red_flag", [self._span(bank, "opening"), self._span(bank, "deposit"),
                                                   self._span(bank, "equity_debit")],
                            [bank.evidence_id], alt=[self._span(bank, "deposit"), self._span(bank, "opening")],
                            numeric=True, observed=obs,
                            note=f"Verified funds {hkd(available)} fall short of the equity {hkd(equity)}; the gap is "
                                 "bridged by a deposit from an undeclared source.")
            decl.append(f"In August 2025 I bought {addr} for {hkd(price)} with a {hkd(mortgage)} mortgage from {lender}; "
                        f"the {hkd(equity)} down payment came from my {sources}.")

        r = self._r("closing")

        def when(line):
            key, text, _ = line
            if key == "opening":
                return (0, "")
            m = __import__("re").match(r"(\d{2})/(\d{2})/(\d{4})", text)
            return (1, f"{m.group(3)}{m.group(2)}{m.group(1)}") if m else (2, "")
        bank.lines.sort(key=when)
        bank.lines.append(("closing", f"30/09/2025 Closing Balance: {hkd(max(balance, 0) + rnd(r.uniform(20_000, 200_000), 1000))}",
                           "Closing Balance"))
        return self._render(client, client_id, " ".join(decl))

    # ------------------------------------------------------------------ render
    def _render(self, client: str, client_id: str, declaration: str) -> Dict[str, Any]:
        docs = []
        final: Dict[str, str] = {}
        for i, d in enumerate(self.docs, 1):
            d.evidence_id = d.evidence_id  # ids are stable; only span numbers depend on final line order
            for j, (key, _, _) in enumerate(d.lines, 1):
                final[f"@{d.evidence_id}|{key}"] = f"DOC{i}_S{j}"
        for g in self.gold:
            for k in ("supporting_or_conflicting_span_ids", "agreed_alternative_span_ids"):
                missing = [x for x in g[k] if x not in final]
                assert not missing, f"{g['claim_id']}: span placeholder(s) with no line: {missing}"
                g[k] = [final[x] for x in g[k]]
        for i, d in enumerate(self.docs, 1):
            raw_parts = list(d.header) + [t for _, t, _ in d.lines]
            raw = "\n".join(raw_parts)
            spans = []
            for j, (key, text, label) in enumerate(d.lines, 1):
                start = raw.index(text)
                sid = f"DOC{i}_S{j}"
                spans.append({"span_id": sid, "evidence_id": d.evidence_id, "start_char": start,
                              "end_char": start + len(text), "text": text, "section_label": label})
            docs.append({"evidence_id": d.evidence_id, "doc_type": d.doc_type, "title": d.title, "issue_date": d.issue_date,
                         "raw_text": raw, "spans": spans, "structured_fields": d.fields})
        # The client packet must not reveal the answer: its tag is neutral. The scenario (what is true) is kept
        # only in the answer key and the manifest.
        truth = "|".join(f"{k}={v}" for k, v in self.variants.items() if v)
        neutral = "generated_counterfactual_twin" if self.split == "counterfactual" else "generated_test_case"
        packet = {"case_id": self.case_id, "split": self.split, "scenario_tag": neutral,
                  "client_id": client_id, "client_name_masked": client, "declaration_narrative": declaration,
                  "documents": docs, "client_memory": None}
        gold = {"case_id": self.case_id, "split": self.split, "scenario_tag": truth,
                "expected_funding_gap_hkd": None,
                "case_notes": f"Generated by src/datagen/generator.py v{GENERATOR_VERSION} (seed {self.seed}). "
                              f"Variants: {self.variants}. " + " ".join(self.notes),
                "gold_claims": self.gold}
        return {"packet": packet, "gold": gold, "companies": self.companies, "properties": self.properties,
                "variants": self.variants}


def flippable(variants: Dict[str, Any]) -> List[Tuple[str, Any, Any]]:
    """Single-fact edits that should flip one claim's verdict (for counterfactual twins)."""
    flips = {"income": {"match": "ird_lower", "ird_lower": "match"},
             "savings": {"match": "bank_lower", "bank_lower": "match"},
             "sale": {"ok": "not_on_title", "not_on_title": "ok", "docs_missing": "ok"},
             "equity": {"covered": "gap_deposit", "gap_deposit": "covered"},
             "bonus": {"pending": "credited", "credited": "pending"}}
    return [(k, variants[k], m[variants[k]]) for k, m in flips.items() if variants.get(k) in m]
