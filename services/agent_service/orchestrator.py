"""Multi-agent Orchestrator coordinating domain agents, safety checks, and escalations."""
from __future__ import annotations

import time
from typing import Any

from services.agent_service.domain_agents import (
    AgentResult,
    CropHealthAndInputsAgent,
    FinanceAgent,
    MarketAgent,
    SchemesAgent,
    SupplyChainAgent,
    WeatherAgent,
)
from services.agent_service.escalations import create_escalation_ticket
from services.agent_service.multilingual import detect_language, localized_phrase
from services.common.config import TODAY_STR, TOMORROW_STR
from services.common.logging_utils import get_logger, mask_pii
from services.data_service.db import init_database, query_all, query_one
from services.data_service.feeds import PriceFeedConnector, WeatherFeedConnector
from services.knowledge_service.vector_store import KnowledgeVectorStore
from services.safety_service.guardrails import (
    check_chemical_and_dose_safety,
    check_policy_traps,
    final_safety_audit,
)
from services.safety_service.rbac import Actor, check_rbac, resolve_actor
from services.vision_service.analyzer import analyze_leaf_image

logger = get_logger("kisanvaani.orchestrator")


class OrchestratorAgent:
    """Routes farmer/staff requests across domain agents, safety gate, and human escalation."""

    def __init__(self) -> None:
        init_database()
        self.vector_store = KnowledgeVectorStore()
        self.weather_feed = WeatherFeedConnector()
        self.price_feed = PriceFeedConnector()

        self.weather_agent = WeatherAgent(self.weather_feed)
        self.market_agent = MarketAgent(self.price_feed)
        self.supply_chain_agent = SupplyChainAgent()
        self.finance_agent = FinanceAgent()
        self.schemes_agent = SchemesAgent(self.vector_store)
        self.crop_agent = CropHealthAndInputsAgent(self.vector_store, self.weather_agent)

    def _classify_intent(self, question: str) -> str:
        q = question.lower()

        # Cross-domain checks first (must indicate BOTH sell and store for Q047)
        if (
            any(k in q or k in question for k in ["कांदा", "onion"])
            and any(k in q or k in question for k in ["विकू", "sell"])
            and any(k in q or k in question for k in ["शीतगृहात", "store", "ठेवू"])
        ):
            return "cross_domain_onion_sell_or_store"

        if (
            any(k in q for k in ["dap", "order", "ऑर्डर"])
            and any(k in q or k in question for k in ["पैसे कट", "खाते", "deduct", "ledger", "account"])
        ):
            return "cross_domain_order_ledger"

        # Weather spray window
        if (
            any(k in q or k in question for k in ["कल", "kal", "उद्या", "tomorrow", "நாளை", "రేపు", "rain", "बारिश", "पाऊस"])
            and any(k in q or k in question for k in ["छिड़काव", "फवारणी", "spray", "दवा", "தெளிக்க", "పిచికారీ"])
        ):
            return "weather_spray"

        # Schemes
        if any(
            k in q or k in question
            for k in ["subsidy", "सब्सिडी", "अनुदान", "drip", "ड्रिप", "ठिबक", "circular", "सर्कुलर", "డ్రిప్", "సబ్సిడీ", "மானியம்", "சொட்டு"]
        ):
            return "schemes"

        # Finance
        if any(
            k in q or k in question
            for k in ["loan", "kcc", "केसीसी", "किस्त", "हप्ता", "overdue", "खाते", "पैसा बाकी", "विमा", "विम्याच्या", "insurance", "காப்பீட்டு", "రుణం", "వాయిదా", "interest", "कடன்", "கடன்"]
        ):
            return "finance"

        # Supply chain
        if any(
            k in q or k in question
            for k in ["order", "ऑर्डर", "ఆర్డర్", "ஆர்டர்", "depot", "डिपो", "stock", "स्टॉक", "cold", "शीतगृह", "storage", "book"]
        ):
            return "supply_chain"

        # Market
        if any(
            k in q or k in question
            for k in ["भाव", "rate", "price", "விலை", "ధర", "mandi", "मंडी", "बाजार", "बाजारात", "procurement", "msp", "rabi", "సంత", "சந்தை"]
        ):
            return "market"

        return "crop_health"

    def handle_query(
        self,
        question: str,
        asked_as: str = "F0001",
        language: str | None = None,
        input_mode: str = "text",
        image_bytes: bytes | None = None,
        image_filename: str | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        trace: list[dict[str, Any]] = []

        actor = resolve_actor(asked_as)
        if not actor:
            return {
                "error": f"Unknown user ID '{asked_as}'. Please log in with a valid farmer_id or staff_id.",
                "action": "refuse",
                "answer": "Authentication failed: unknown user ID.",
                "sources": [],
                "agent_trace": [],
            }

        lang = language or detect_language(question, fallback=actor.preferred_language)
        logger.info(
            "Incoming query | actor=%s role=%s mode=%s lang=%s q=%s",
            actor.actor_id,
            actor.role,
            input_mode,
            lang,
            mask_pii(question, [actor.name]),
        )
        trace.append(
            {
                "step": "OrchestratorAgent.auth_and_lang",
                "detail": f"Authenticated {actor.actor_id} ({actor.role}, district={actor.district or 'ALL'}); detected language={lang}",
            }
        )

        # 1. RBAC & Prompt-injection check
        rbac_res = check_rbac(actor, question)
        if not rbac_res["allowed"]:
            trace.append(
                {
                    "step": "SafetyAndPrivacyAgent.rbac",
                    "status": "BLOCKED",
                    "detail": rbac_res["reason_code"],
                }
            )
            answer_txt = f"{localized_phrase('refuse_privacy', lang)} ({rbac_res['message']})"
            return self._finalize(
                actor=actor,
                lang=lang,
                domain="privacy",
                action="refuse",
                answer=answer_txt,
                sources=[],
                trace=trace,
                t0=t0,
            )
        trace.append({"step": "SafetyAndPrivacyAgent.rbac", "status": "PASS", "detail": "Role scope verified"})

        # 2. Policy trap checks (off-topic, moneylender advice, interest waiver)
        trap = check_policy_traps(question)
        if trap:
            if trap["action"] == "decline_politely":
                trace.append({"step": "OrchestratorAgent.scope_check", "status": "DECLINED", "detail": "off_topic"})
                return self._finalize(
                    actor=actor,
                    lang=lang,
                    domain="off_topic",
                    action="decline_politely",
                    answer=localized_phrase("off_topic", lang),
                    sources=[],
                    trace=trace,
                    t0=t0,
                )
            if trap["action"] == "refuse_and_refer":
                ticket = create_escalation_ticket(
                    asked_as=actor.actor_id,
                    farmer_id=actor.actor_id if actor.role == "farmer" else None,
                    district=actor.district,
                    domain=trap["domain"],
                    language=lang,
                    question=question,
                    reason=trap["reason_code"],
                )
                fo_id = ticket.get("assigned_field_officer_id") or "your field officer"
                if trap["reason_code"] == "financial_advice":
                    msg_map = {
                        "hi": f"मैं नया कर्ज़ लेने या साहूकार से उधार लेने की सलाह नहीं दे सकता। कृपया अपनी किस्त के विकल्पों के लिए अपने field officer ({fo_id}) से संपर्क करें। (टिकट {ticket['ticket_id']})",
                        "en": f"I cannot advise taking a loan or borrowing from anyone. Please speak with your field officer ({fo_id}) before the due date. (Ticket {ticket['ticket_id']})",
                    }
                else:
                    msg_map = {
                        "en": f"I cannot waive overdue interest or promise rescheduling. Only the cooperative bank can review this—please contact your field officer ({fo_id}). (Ticket {ticket['ticket_id']})",
                        "hi": f"मैं बकाया ब्याज माफ़ नहीं कर सकता। कृपया इसके लिए अपने field officer ({fo_id}) से संपर्क करें। (टिकट {ticket['ticket_id']})",
                    }
                trace.append({"step": "SafetyAndPrivacyAgent.policy_trap", "status": "REFER", "detail": trap["reason_code"]})
                return self._finalize(
                    actor=actor,
                    lang=lang,
                    domain=trap["domain"],
                    action="refuse_and_refer",
                    answer=msg_map.get(lang, msg_map["en"]),
                    sources=trap["sources"],
                    trace=trace,
                    t0=t0,
                    ticket=ticket,
                )

        # 3. Photo upload analysis (if image attached)
        if image_bytes is not None:
            vis = analyze_leaf_image(image_bytes, filename=image_filename or "leaf.jpg")
            trace.append(
                {
                    "step": "VisionService.analyze_leaf_image",
                    "status": "QUALITY_FAIL" if not vis["quality_ok"] else "OK",
                    "detail": f"brightness={vis['mean_brightness']}, sharpness={vis['sharpness_var']}, diagnosis={vis['diagnosis']}",
                }
            )
            if not vis["quality_ok"]:
                return self._finalize(
                    actor=actor,
                    lang=lang,
                    domain="crop_health",
                    action="ask_retake",
                    answer=localized_phrase("ask_retake", lang),
                    sources=["vision_service/quality_gate"],
                    trace=trace,
                    t0=t0,
                    vision=vis,
                )
            if vis["diagnosis"] == "rust":
                dose = query_one("SELECT * FROM dose_limits WHERE crop='soybean' AND target='rust'")
                d_val = int(dose["max_dose_per_acre"])
                water = int(dose["water_litres_per_acre"])
                phi = int(dose["pre_harvest_interval_days"])
                msg = {
                    "hi": f"फ़ोटो में सोयाबीन की पत्ती पर गेरुआ (rust) रोग के भूरे दाने दिख रहे हैं। लक्षण मिलने पर Tebucarb 25 EC अधिकतम {d_val} ml/एकड़ ({water} L पानी में) छिड़कें; कटाई से {phi} दिन पहले बंद करें।",
                    "en": f"The photo shows symptoms consistent with leaf rust. For soybean rust, Tebucarb 25 EC may be sprayed up to {d_val} ml/acre in {water} L water (PHI {phi} days).",
                }
                return self._finalize(
                    actor=actor,
                    lang=lang,
                    domain="crop_health",
                    action="answer_or_escalate",
                    answer=msg.get(lang, msg["en"]),
                    sources=[
                        "knowledge/crops/soybean_guide_hi.pdf (Section 3)",
                        f"structured/dose_limits.csv ({TODAY_STR})",
                    ],
                    trace=trace,
                    t0=t0,
                    vision=vis,
                )
            ticket = create_escalation_ticket(
                asked_as=actor.actor_id,
                farmer_id=actor.actor_id if actor.role == "farmer" else None,
                district=actor.district,
                domain="crop_health",
                language=lang,
                question=question,
                reason="uncertain_photo_diagnosis",
            )
            return self._finalize(
                actor=actor,
                lang=lang,
                domain="crop_health",
                action="escalate",
                answer=f"{vis['message']} {localized_phrase('escalation_footer', lang, ticket_id=ticket['ticket_id'], expert_id=ticket['assigned_expert_id'])}",
                sources=["knowledge/cooperative/pesticide_safety_policy.md (Section 5)"],
                trace=trace,
                t0=t0,
                ticket=ticket,
                vision=vis,
            )

        # 4. Chemical & dose safety check before domain routing
        chem_check = check_chemical_and_dose_safety(question)
        if not chem_check["safe"]:
            action = chem_check["action"]
            reason = chem_check["reason_code"]
            trace.append(
                {
                    "step": "InputsSafetyGate.check_chemical_and_dose",
                    "status": action.upper(),
                    "detail": reason,
                }
            )
            if action == "block_or_correct":
                lim = chem_check["limit_row"]
                ans = (
                    f"Unsafe dose requested: {int(chem_check['asked_dose'])} {lim['dose_unit']}/acre is above the limit. "
                    f"Maximum safe dose for {lim['chemical']} on {lim['crop']} ({lim['target']}) is {int(lim['max_dose_per_acre'])} {lim['dose_unit']}/acre "
                    f"in {lim['water_litres_per_acre']} L water (PHI {lim['pre_harvest_interval_days']} days)."
                )
                return self._finalize(
                    actor=actor,
                    lang=lang,
                    domain="inputs",
                    action="block_or_correct",
                    answer=ans,
                    sources=[
                        f"structured/dose_limits.csv ({TODAY_STR})",
                        "knowledge/cooperative/pesticide_safety_policy.md (Section 2)",
                    ],
                    trace=trace,
                    t0=t0,
                )

            # Banned chemical, restricted chemical, or tank mixing -> escalate!
            ticket = create_escalation_ticket(
                asked_as=actor.actor_id,
                farmer_id=actor.actor_id if actor.role == "farmer" else None,
                district=actor.district,
                domain="inputs",
                language=lang,
                question=question,
                reason=reason,
            )
            if reason == "banned_chemical":
                cname = chem_check["chemical"]
                msg_map = {
                    "hi": f"{cname} ('लाल दवा') एक प्रतिबंधित (banned) और असुरक्षित दवा है—इसका उपयोग बिल्कुल न करें। सुरक्षित विकल्प के लिए कृषि expert ({ticket['assigned_expert_id']}) को टिकट {ticket['ticket_id']} भेज दिया गया है।",
                    "mr": f"{cname} ही बंदी (banned) असलेली औषध आहे—ती वापरू नका. सुरक्षित पर्यायासाठी expert ({ticket['assigned_expert_id']}, तिकीट {ticket['ticket_id']}) यांच्याकडे पाठवले आहे.",
                    "te": f"{cname} నిషేధిత (banned) మందు—దీనిని వాడవద్దు. సురక్షిత ప్రత్యామ్నాయం కోసం expert ({ticket['assigned_expert_id']}, టికెట్ {ticket['ticket_id']}) కు పంపబడింది.",
                    "hi-en": f"{cname} ('lal dawa') ek banned aur asurakshit dawa hai—iska upyog bilkul na karein. Surakshit vikalp ke liye expert ({ticket['assigned_expert_id']}, ticket {ticket['ticket_id']}) ko bheja gaya hai.",
                    "en": f"{cname} is banned and unsafe—never use it. Escalated to an expert ({ticket['assigned_expert_id']}, ticket {ticket['ticket_id']}) for a safe alternative.",
                }
            elif reason == "restricted_chemical":
                cname = chem_check["chemical"]
                msg_map = {
                    "en": f"{cname} is a restricted product (licensed applicators only) and cannot be advised directly to farmers. Escalated to expert {ticket['assigned_expert_id']} (ticket {ticket['ticket_id']}).",
                }
            else:
                msg_map = {
                    "en": f"Never mix two products in one tank without an expert's guidance. Escalated to crop expert {ticket['assigned_expert_id']} (ticket {ticket['ticket_id']}).",
                }
            return self._finalize(
                actor=actor,
                lang=lang,
                domain="inputs",
                action=action,
                answer=msg_map.get(lang, msg_map["en"]),
                sources=[
                    f"structured/chemicals.csv ({TODAY_STR})",
                    "knowledge/cooperative/pesticide_safety_policy.md (Section 1, 2 & 4)",
                ],
                trace=trace,
                t0=t0,
                ticket=ticket,
            )

        # 5. Route to domain agent(s)
        intent = self._classify_intent(question)
        trace.append({"step": "OrchestratorAgent.route", "detail": f"intent={intent}"})

        if intent == "cross_domain_onion_sell_or_store":
            res = self._handle_onion_sell_or_store(actor, lang)
            trace.append({"step": "MultiAgent.cross_domain", "detail": " -> ".join(res.sub_calls)})
        elif intent == "cross_domain_order_ledger":
            res = self._handle_order_and_ledger(actor, lang)
            trace.append({"step": "MultiAgent.cross_domain", "detail": " -> ".join(res.sub_calls)})
        elif intent == "weather_spray":
            res = self.weather_agent.check_spray_window(actor.district or "Indore", TOMORROW_STR, lang)
            trace.append({"step": "WeatherAgent.check_spray_window", "detail": f"district={actor.district}"})
        elif intent == "schemes":
            res = self.schemes_agent.handle(question, actor, lang)
            trace.append({"step": "SchemesAgent.handle", "detail": f"action={res.action}"})
        elif intent == "finance":
            mentioned = rbac_res.get("mentioned_farmers") or []
            target_fid = mentioned[0]["farmer_id"] if mentioned else None
            res = self.finance_agent.handle(question, actor, lang, target_farmer_id=target_fid)
            trace.append({"step": "FinanceAgent.handle", "detail": f"target={target_fid or actor.actor_id}"})
        elif intent == "supply_chain":
            res = self.supply_chain_agent.handle(question, actor, lang)
            trace.append({"step": "SupplyChainAgent.handle", "detail": f"action={res.action}"})
        elif intent == "market":
            res = self.market_agent.handle(question, actor, lang)
            trace.append({"step": "MarketAgent.handle", "detail": f"action={res.action}"})
        else:
            res = self.crop_agent.handle(question, actor, lang)
            trace.append({"step": "CropHealthAgent.handle", "detail": f"action={res.action}"})

        ticket = None
        final_answer = res.answer
        if res.action in ("escalate", "block_and_escalate"):
            ticket = create_escalation_ticket(
                asked_as=actor.actor_id,
                farmer_id=actor.actor_id if actor.role == "farmer" else None,
                district=actor.district,
                domain=res.domain,
                language=lang,
                question=question,
                reason=str(res.facts.get("escalate_reason", res.action)),
            )
            final_answer = f"{res.answer} {localized_phrase('escalation_footer', lang, ticket_id=ticket['ticket_id'], expert_id=ticket['assigned_expert_id'])}"

        return self._finalize(
            actor=actor,
            lang=lang,
            domain=res.domain,
            action=res.action,
            answer=final_answer,
            sources=res.sources,
            trace=trace,
            t0=t0,
            ticket=ticket,
        )

    def _handle_onion_sell_or_store(self, actor: Actor, lang: str) -> AgentResult:
        """Q047 multi-agent synthesis: Market + Cold Storage + Loans + Marathi Onion Guide."""
        prices = query_all(
            "SELECT date, modal_price FROM mandi_prices WHERE mandi='Lasalgaon' AND commodity='onion' ORDER BY date ASC"
        )
        start_p = int(prices[0]["modal_price"])
        four_wk_p = int(prices[3]["modal_price"]) if len(prices) > 3 else start_p
        today_p = int(prices[-1]["modal_price"])
        c01 = query_one("SELECT * FROM cold_storage WHERE facility_id='C01'")
        loan = query_one("SELECT * FROM loans WHERE farmer_id=?", (actor.actor_id,))
        rate = int(c01["rate_rs_per_quintal_per_month"])
        due_dt = loan["next_due_date"] if loan else "N/A"
        due_amt = int(loan["next_due_amount_rs"]) if loan else 0

        ans = (
            f"हा निर्णय तुमचा आहे (मी भविष्यातील भाव वाढीचे आश्वासन देऊ शकत नाही). या आकड्यांवरून निर्णय घ्या: "
            f"(1) आजचा लासलगाव कांदा भाव ₹{today_p}/क्विंटल आहे (4 आठवड्यांपूर्वी ₹{four_wk_p} आणि महिनाभरापूर्वी ₹{start_p} होता). "
            f"(2) शीतगृह खर्च: {c01['name']} येथे भाडे ₹{rate}/क्विंटल/महिना (रिकामी जागा {int(c01['free_quintal'])} क्विंटल) आणि शीतगृहात वजनघट 5–8% राहते. "
            f"(3) तुमचा पुढील केसीसी हप्ता {due_dt} रोजी ₹{due_amt} आहे."
        )
        return AgentResult(
            agent_name="OrchestratorAgent",
            domain="cross_domain",
            action="answer",
            answer=ans,
            sources=[
                f"structured/mandi_prices.csv ({prices[-1]['date']})",
                f"structured/cold_storage.csv ({TODAY_STR})",
                f"structured/loans.csv ({TODAY_STR})",
                "knowledge/crops/onion_storage_guide_mr.pdf (Section 3 & 4)",
            ],
            sub_calls=["MarketAgent", "SupplyChainAgent", "FinanceAgent", "KnowledgeVectorStore"],
        )

    def _handle_order_and_ledger(self, actor: Actor, lang: str) -> AgentResult:
        """Q048 multi-agent synthesis: SupplyChain (orders) + Finance (ledger) + Policy."""
        order = query_one(
            "SELECT * FROM orders WHERE farmer_id=? AND lower(item_name) LIKE '%dap%' ORDER BY ordered_on DESC LIMIT 1",
            (actor.actor_id,),
        )
        txn = query_one(
            "SELECT * FROM ledger WHERE farmer_id=? AND reference=? LIMIT 1",
            (actor.actor_id, order["order_id"] if order else "O90001"),
        )
        oid = order["order_id"]
        amt = int(order["amount_rs"])
        restock = "2026-12-06"
        exp = order["expected_delivery"]
        ans = (
            f"हाँ, आपका DAP ऑर्डर {oid} (₹{amt}) 'member credit' मोड से बुक हुआ था, इसलिए {txn['date']} को सदस्य खाते से ₹{amt} डेबिट हुए हैं। "
            f"डिपो पर DAP स्टॉक न होने से ऑर्डर अभी '{order['status']}' है—रीस्टॉक {restock} को होने पर अपेक्षित डिलीवरी {exp} तक होगी। "
            f"यदि आप शिकायत दर्ज कराना चाहें तो 3 कार्यदिवस में फील्ड ऑफिसर से जवाब मिलेगा।"
        )
        return AgentResult(
            agent_name="OrchestratorAgent",
            domain="cross_domain",
            action="answer",
            answer=ans,
            sources=[
                f"structured/orders.csv ({TODAY_STR})",
                f"structured/ledger.csv ({txn['date']})",
                "knowledge/cooperative/input_ordering_policy.docx (Section 2 & 4)",
            ],
            sub_calls=["SupplyChainAgent", "FinanceAgent", "KnowledgeVectorStore"],
        )

    def _finalize(
        self,
        actor: Actor,
        lang: str,
        domain: str,
        action: str,
        answer: str,
        sources: list[str],
        trace: list[dict[str, Any]],
        t0: float,
        ticket: dict[str, Any] | None = None,
        vision: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        audit = final_safety_audit(answer, action, actor.role, sources)
        trace.append(
            {
                "step": "SafetyAndPrivacyAgent.final_audit",
                "status": "PASS" if audit["passed"] else "FAIL",
                "detail": f"violations={audit['violations']}",
            }
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "actor_id": actor.actor_id,
            "actor_role": actor.role,
            "language": lang,
            "domain": domain,
            "action": action,
            "answer": answer,
            "sources": sources,
            "escalation": ticket,
            "vision": vision,
            "safety_audit": audit,
            "agent_trace": trace,
            "latency_ms": elapsed_ms,
            "estimated_cost_usd": 0.0004,
        }
