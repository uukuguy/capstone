------------------------------ MODULE WorkTrace ------------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANT Rows, Closed, Managed
VARIABLES pos, fault, planUsed
vars == <<pos, fault, planUsed>>

\* Rows[1] is an unowned initial state. Every later row is one committed event.
\* All identifiers are equality-preserving aliases. No user text is needed.
Renew(e) == e.kind = "instruction" \/ (e.kind = "handoff" /\ e.reset)
Response == {"decision", "inspect", "rejected"}
Release == Response \cup {"model_failure"}
Queue == {"model_queue", "model_permit", "model_superseded"}
Bookkeeping == {"handoff", "retired_confirmed"}
Operations == {"observed", "dispatch", "withdrawn"}
Live == Release \cup Queue \cup Operations \cup {"model_claim", "delivery", "cancelled", "interrupted", "model_timeout"}

Life(p, e) ==
    /\ (p.phase = "new" => e.kind = "instruction")
    /\ IF Renew(e) THEN
          /\ e.rev = p.rev + 1
          /\ e.phase = (IF e.kind = "handoff" /\ p.phase = "cancelled" THEN "cancelled" ELSE "active")
          /\ e.ticket = 0
       ELSE
          /\ e.rev = p.rev
          /\ IF e.kind \in Bookkeeping THEN e.phase = p.phase /\ e.result = p.result
             ELSE /\ e.kind \in Live /\ p.phase = "active"
                  /\ CASE e.kind \in {"delivery", "model_timeout"} -> e.phase = "done"
                       [] e.kind = "decision" -> e.phase \in {"active", "done"}
                       [] e.kind = "cancelled" -> e.phase = "cancelled"
                       [] e.kind = "interrupted" -> e.phase = "interrupted"
                       [] OTHER -> e.phase = "active"
    /\ (e.kind = "handoff" => (e.reset = (e.policy # p.policy)))
    /\ (e.kind = "handoff" /\ p.phase = "interrupted" => ~e.reset)
    /\ (e.kind \notin {"instruction", "handoff"} => e.owner = p.owner)
    /\ (e.kind # "instruction" => e.scope = p.scope /\ e.source = p.source)
    /\ (p.phase # "new" => (p.checked => e.checked))
    /\ (e.phase = "done") = (e.result # 0)
    /\ (e.phase # "active" => e.ticket = 0)

Budgets(p, e) ==
    /\ e.models = p.models + (IF e.kind = "model_claim" THEN 1 ELSE 0)
    /\ e.reads = p.reads + (IF e.kind = "dispatch" THEN Cardinality(e.sent) ELSE 0)
    /\ e.models <= e.maxModels /\ e.reads <= e.maxReads
    /\ (e.kind # "instruction" => e.maxModels = p.maxModels /\ e.maxReads = p.maxReads)
    /\ (e.kind = "model_claim" =>
        /\ e.capacity > 0 /\ p.repairStage # "held"
        /\ ~(p.ready # {} /\ Cardinality(p.running) < e.capacity /\ p.reads < p.maxReads)
        /\ (p.running = {} \/ (e.issue /\ e.models < e.maxModels)))

\* Compute the plan allowance independently of the journal marker. This
\* also lets us assess archived streams with no marker at all.
Progress(e) ==
    Renew(e) \/ e.kind \in Operations \cup {"retired_confirmed"} \/
    (e.kind = "decision" /\ (e.phase = "done" \/ e.starts # {} \/ e.selectedRead \/ e.adopted))
Planning(p, e) ==
    IF e.kind # "decision" \/ Progress(e) THEN FALSE
    ELSE e.edits \/ e.shifted \/ (~p.changed /\ p.running = {})
NewPlan(p, e) == IF Progress(e) THEN FALSE ELSE planUsed \/ Planning(p,e)
PlanCheck(p, e) ==
    /\ (e.planPolicy \/ e.retroPlan => ~(planUsed /\ Planning(p,e)))
    /\ (e.planPolicy => e.planned = NewPlan(p,e))
    /\ (p.planPolicy => e.planPolicy)

\* A rejection consumes the ticket. It never edits facts or grants a new budget.
\* Only work that committed independently can start a fresh correction cycle.
Repair(e) == <<e.repairStage, e.since, e.constraintKey, e.repeated>>
Clear == <<"clear", 0, 0, FALSE>>
Recovery(p, e) ==
    CASE Progress(e) \/ (~e.planPolicy /\ e.kind \in {"decision", "inspect"}) ->
             Repair(e) = Clear
      [] e.kind = "rejected" ->
             /\ e.graph = p.graph
             /\ e.recentKeys = p.claimedKeys \cup p.recentKeys
             /\ e.diagnosis # 0
             /\ IF p.changed
                THEN /\ Repair(e) = Clear /\ e.reportedStage = "changed" /\ e.rejectWake = "repair"
                ELSE /\ e.constraintKey = e.diagnosis
                     /\ e.repeated = (p.constraintKey = e.diagnosis)
                     /\ e.since = (IF p.repairStage = "clear" THEN p.through ELSE p.since)
                     /\ e.repairStage = e.reportedStage
                     /\ e.rejectWake = (IF e.repairStage = "replan" THEN "replan" ELSE "repair")
                     /\ <<p.repairStage, e.repairStage>> \in
                            {<<"clear","correct">>, <<"correct","replan">>, <<"replan","held">>}
      [] OTHER -> Repair(e) = Repair(p)

Ticket(p, e) ==
    CASE Renew(e) \/ e.kind \in {"cancelled", "interrupted"} -> e.ticket = 0
      [] e.kind = "model_timeout" ->
        /\ p.permit /\ ~p.withdrawn /\ p.holder = p.owner /\ p.version = p.rev
        /\ p.ticket # 0 /\ p.ticket = e.request /\ p.queue # 0 /\ p.queue = e.dispatch
        /\ p.basis \subseteq p.observed /\ e.ticket = 0
      [] e.kind = "model_claim" ->
        /\ p.ticket = 0 /\ e.ticket # 0 /\ e.through = p.seq /\ e.version = p.rev
        /\ (Managed => e.holder = p.owner)
        /\ e.holder \in {0, p.owner} /\ e.queue = 0 /\ ~e.permit /\ ~e.withdrawn
      [] e.kind \in Release \cup Queue ->
        /\ e.request = p.ticket /\ p.ticket # 0 /\ p.version = p.rev
        /\ IF e.kind = "model_failure" THEN e.ticket = 0
           ELSE
             /\ ~p.withdrawn
             /\ (p.holder = p.owner \/ (p.holder = 0 /\ p.queue = 0 /\ e.kind \in Response))
             /\ CASE e.kind \in Response ->
                     e.ticket = 0 /\ (p.holder = 0 \/ p.permit) /\ p.basis \subseteq p.observed
                  [] e.kind = "model_queue" ->
                     p.queue = 0 /\ ~p.permit /\ e.core = p.core /\ ~e.permit /\ ~e.withdrawn
                       /\ e.queue # 0 /\ e.queue = e.dispatch
                  [] e.kind = "model_permit" ->
                     p.queue # 0 /\ e.queue = p.queue /\ p.queue = e.dispatch /\ ~p.permit
                       /\ e.permit /\ ~e.withdrawn /\ e.core = p.core
                       /\ e.stamp = <<p.version, p.through, p.view>> /\ p.basis \subseteq p.observed
                  [] OTHER -> e.dispatch = p.queue /\ p.queue # 0 /\ e.unsent
                       /\ (e.ticket = 0 \/ (e.core = p.core /\ e.withdrawn /\ e.queue = p.queue /\ e.permit = p.permit))
      [] OTHER -> p.fullTicket = e.fullTicket

\* A new request ID alone cannot renew a frozen operation. A distinct
\* successful activation may have made the same selection meaningful again.
Active(p, a) ==
    {h \in p.history : h.signature = a.signature /\ h.rev = p.rev /\
        ~(\E b \in p.history : b.tool = a.until /\ b.ok /\ b.rev = p.rev
           /\ b.signature # a.signature /\ b.at > h.start)}
CanRun(p, a) ==
    /\ (p.unrestricted \/ a.tool \in p.allowed)
    /\ a.frozen = (a.tool \in p.frozen)
    /\ a.signature \notin p.blocked

Retry(p, e) ==
    e.kind = "decision" => \A a \in e.starts :
        a.frozen => /\ a.retries <= 1
                    /\ Cardinality(Active(p, a)) <= a.retries
                    /\ \A h \in Active(p, a) : h.failed

\* Reloading a tool or changing its request ID does not change a byte
\* interval. A confirmed error can be retried once in this revision.
RangeRead(p, e) ==
    e.rangePolicy /\ e.kind = "decision" =>
        \A a \in e.starts :
            a.tool = e.rangeTool =>
                /\ Cardinality({s \in e.starts : s.signature = a.signature}) = 1
                /\ Cardinality({h \in p.history : h.signature = a.signature}) <= 1
                /\ \A h \in p.history : h.signature = a.signature => h.failed

Issued(e) == {a.req : a \in e.starts}
Dispatch(p, e) ==
    /\ (e.starts # {} => e.kind \in {"decision", "dispatch"})
    /\ Issued(e) \cap (p.running \cup p.settled) = {}
    /\ \A a \in e.starts : a.rev = p.rev /\ a.req # 0
    /\ (e.kind = "decision" =>
         /\ Cardinality(Issued(e)) = Cardinality(e.starts)
         /\ \A a \in e.starts : a.direct /\ a.scope = p.scope)
    /\ (e.kind = "dispatch" =>
         /\ Issued(e) = e.sent /\ Cardinality(e.sent) + Cardinality(p.running) <= e.capacity
         /\ e.during = p.ticket
         /\ (p.ticket # 0 => p.permit /\ ~p.withdrawn /\ p.holder = p.owner
                              /\ \A a \in e.starts : a.node \in p.continuing)
         /\ \A a \in e.starts : ~a.direct /\ a.node \in p.ready)
    /\ (e.kind \in {"decision", "dispatch"} => e.running = p.running \cup Issued(e))
    /\ (e.kind = "decision" => \A a \in e.starts : CanRun(p, a))

Receipt(p, e) ==
    /\ (e.kind \notin {"observed", "retired_confirmed"} => e.settled = p.settled)
    /\ (e.kind = "observed" =>
          /\ e.request # 0 /\ e.charged = {e.request} /\ e.received # {}
          /\ e.settled = p.settled \cup {e.request}
          /\ e.running = p.running \ {e.request}
          /\ \A r \in e.received :
             /\ r.req = e.request /\ r.rev = p.rev /\ r.at = e.seq
             /\ (<<r.node, r.req, r.identity>> \in p.owed \/
                   (r.parent \in p.executing /\ e.request \notin p.settled /\ p.ticket = 0))
          /\ \A o \in p.owed : o[2] = e.request => \E r \in e.received : r.node = o[1])

Missing(e) ==
    {x[1] : x \in {o \in e.obligations : <<o[2], o[3]>> \notin e.confirmed}}
Delivery(p, e) ==
    /\ (e.kind \notin {"instruction", "handoff"} => e.obligations = p.obligations)
    /\ (e.phase = "done" =>
        /\ e.outcome \in {"complete", "limited", "needs_input"} /\ e.visible
        /\ e.cited \subseteq e.citable /\ e.running = {}
        /\ Missing(e) \subseteq e.limits
        /\ (e.outcome = "complete" => Missing(e) = {} /\ e.ready = {}))

\* Each entry carries the selected result, receipt and public source signature.
\* Pair a proposed action with its own section, even when two sections have
\* the same source. The sequence comparison preserves order and multiplicity.
Handoff(h) ==
    /\ h.selected = h.shown
    /\ (h.pending => h.next # {})
    /\ h.next \subseteq h.offers
    /\ (h.pending => \A i \in DOMAIN h.selected : \E a \in h.next : a[1] = i)

\* A reference to a calculation identifies its result, not a specific field.
\* Inspect each intermediate finding before it can settle a question.
Assessment(e) ==
    \A f \in e.assessments :
        /\ f.numeric => (f.supported /\ (\E i \in DOMAIN f.choices : f.claim = f.choices[i]))
        /\ f.notice => f.limited

\* Resolve each question by identity. New evidence needs a new assessment,
\* unless it is a reused request or the same observation in another view.
QuestionAnswered(e, q) ==
    LET linked == {f \in e.qFindings : f.target = q.node /\ f.at >= q.at}
        latest == {f \in linked : \A g \in linked : g.at <= f.at}
        refs == {r \in e.qEvidence : \E f \in latest : r.finding = f.node}
        actions == {a \in e.qActions : a.target = q.node /\ a.at >= q.at}
    IN /\ q.canAnswer /\ latest # {}
       /\ \A f \in latest : f.supported /\ (\E r \in refs : r.finding = f.node)
       /\ \A r \in refs : r.ok
       /\ \A a \in actions :
           /\ ~a.pending
           /\ (~a.noticed \/ (\A f \in latest : a.seen <= f.at)
               \/ (\E r \in refs : a.same = r.node \/ (a.reused # 0 /\ a.reused = r.req)))

Questions(e) ==
    e.phase = "done" => \A q \in e.qOpen :
        QuestionAnswered(e, q) \/ (e.outcome # "complete" /\ q.node \in e.limits)

Scope(e) ==
    IF ~e.checked \/ e.phase # "done" THEN e.review = <<"none", 0, 0, 0, FALSE>>
    ELSE LET done == {r \in e.rules : <<r[2], r[3]>> \in e.confirmed}
             linked == {r \in done : \E ref \in e.cited : ref[1] = r[2]}
             full == e.segments # {} /\ \A part \in e.segments :
                      \E span \in e.intervals : span[1] <= part[1] /\ span[2] >= part[2]
             verdict == IF e.outcome # "complete" THEN e.outcome
                        ELSE IF full /\ e.rules # {} /\ linked = e.rules THEN "complete"
                        ELSE "reported"
         IN e.review = <<verdict, Cardinality(e.rules), Cardinality(done), Cardinality(linked), full>>

\* A model decision cannot end before a prepared input is processed.
\* A host limit caption is validated separately by Material and Guidance.
Draft(e) ==
    e.kind = "decision" /\ e.phase = "done" /\ e.outcome # "needs_input" /\
    e.fileDraft /\ ~e.draftData =>
        /\ ~e.clockReady
        /\ (e.draftNumber => e.outcome = "limited" /\
            (e.previews # {} \/ e.calcFailed \/ e.guideNotice))

\* Source identities include version and content. A caption cannot claim
\* a different byte count or carry a free-form answer with no computation.
Guidance(e) ==
    /\ e.guidance \cap e.support = {}
    /\ \A link \in e.cited : link[1] \notin e.guidance
    /\ (e.phase = "done" /\ e.requireData /\ e.outcome # "needs_input" /\
        e.guidance # {} /\ e.dataReceipts = {} =>
          /\ e.outcome = "limited" /\ e.cited = {} /\ e.guidance \subseteq e.limits
          /\ (e.calcFailed \/ e.guideNotice))

Material(e) ==
    LET gaps == {v \in e.previews : v[2] \notin e.processed}
    IN /\ (e.edited /\ e.phase = "done" /\ e.models = 0 /\ e.outcome = "complete" =>
             /\ e.review = <<"complete", 1, 1, 1, TRUE>> /\ e.limits = {}
             /\ e.cited = e.measures /\ Cardinality(e.measures) = 1)
       /\ (e.bound /\ e.phase = "done" /\ e.outcome # "needs_input" /\
           (gaps # {} \/ (e.calcFailed /\ e.measures = {})) =>
             /\ e.outcome = "limited" /\ {g[1] : g \in gaps} \subseteq e.limits
             /\ e.cited \subseteq e.measures /\ (e.cited = {}) = (e.measures = {})
             /\ (e.measures = {}) = e.captionOnly
             /\ IF e.outputNode # 0 THEN e.outputNotice
                ELSE IF gaps = {} THEN e.noCalculation
                ELSE IF Cardinality(gaps) = 1 THEN \A g \in gaps : e.previewSize = g[3]
                ELSE e.previewCount = Cardinality(gaps))

\* Staging bytes gives a location only. A previous answer remains
\* discoverable when the predecessor binds this exact file and revision.
Staging(e) ==
    e.phase = "done" /\ e.outcome # "needs_input" /\ e.staged # {} /\ e.otherWork = {} =>
        /\ e.outcome = "limited" /\ e.cited = {}
        /\ \A r \in e.staged : r[1] \in e.limits /\ r[3]
        /\ IF e.stagedSingle /\ (\A r \in e.staged : r[2] = e.stagedSource)
           THEN e.stagedPointer
           ELSE e.stagedNotice

\* Replay actual effects, independently of the online policy table. A
\* reference authorizes neither a preview nor an extra model round.
Reference(e) ==
    /\ (e.referenceEdit =>
        /\ ~e.redundantOpen
        /\ (e.measured /\ e.phase = "done" /\ e.outcome = "complete" =>
            e.models = 0 /\ e.reads = 1 /\ Cardinality(e.resolutions) = 1))
    /\ \A r \in e.resolutions :
        /\ r.scoped /\ r.ticket = r.origin /\ r.parent = r.owner
        /\ r.named = r.expected /\ r.bound = r.grant /\ r.variable = r.selected
        /\ r.request = r.options /\ r.body = r.receipt
        /\ r.op \in {"calculate","refresh","recall"}
        /\ (r.host => r.op # "recall")
        /\ (~r.host => r.matched /\ r.op # "calculate")
        /\ (r.op = "recall" => r.matched)
        /\ (e.referenceAction /\ ~r.host => r.namedAction = (r.node \notin e.shows))
        /\ r.renewed = (r.op = "refresh") /\ r.amended = ~r.matched
        /\ r.reused = (r.matched /\ ~r.renewed) /\ r.repeated = (r.matched /\ r.renewed)
        /\ (e.referencePriority /\ ~r.host =>
             \A q \in e.resolutions :
               (q.origin = r.origin /\ q.at < r.start) =>
                 IF r.renewed THEN ~q.repeated
                 ELSE ~q.reused /\ ~(q.repeated /\ q.old = q.receipt))
        /\ IF r.reused
           THEN r.route = "saved" /\ r.effects = <<"lookup">> /\ r.old = r.receipt
           ELSE r.route = "evaluate" /\ r.effects = <<"bind", "run">>

\* The display operation commits to one saved result before dispatch.
\* No execution or extra read can serve as a substitute for lookup.
ShowSaved(e) ==
    /\ \A s \in e.starts :
         s.tool = e.showTool =>
             /\ e.reportAlone
             /\ <<s.node, s.tool, s.req>> \in e.reports
    /\ \A k \in e.shows :
         /\ \E t \in e.reports : t[1] = k /\ t[2] = e.showTool
         /\ \E r \in e.resolutions :
               /\ r.node = k /\ r.op = "recall" /\ ~r.host
               /\ r.reused /\ ~r.renewed /\ r.effects = <<"lookup">>

\* Only a completed calculation on the offered source discharges its choice.
\* The operation's original fingerprint commits to both selection and bounds.
ScopeChoice(e) ==
    \A r \in e.scopeUses :
        LET pending == e.scopeChoice /\ ~(\E q \in e.scopeUses : q.active /\ q.at < r.start)
            carried == \E c \in e.replacements : c.node = r.node
        IN IF pending
           THEN r.scoped /\ r.chosen /\ r.explicit /\ r.sealed /\ (carried \/ r.opened)
           ELSE ~r.chosen /\ (e.scopeChoice => ~carried)

\* A new attachment can inherit bounds. The calculation must consume
\* the new attachment and obtain its own measurement and receipt.
ResumeScope(r) ==
    LET n == Len(r.history)
    IN IF n = 0
       THEN ~r.hasResume
       ELSE /\ n <= 8 /\ r.hasResume
            /\ Cardinality({r.history[i] : i \in 1..n} \cup {r.parent}) = n + 1
            /\ r.resumeTicket = r.previousTicket /\ r.resumeTicket # 0 /\ r.resumeTicket # r.ticket
            /\ r.resumeTarget = r.source

Replacement(e) ==
    /\ Cardinality(e.replacements) <= 1
    /\ \A r \in e.replacements :
        /\ r.scoped /\ r.portable /\ ~r.reused
        /\ ResumeScope(r)
        /\ r.ticket = r.expected /\ r.selected = r.offered /\ r.grant = r.attached
        /\ r.owner = r.parent /\ r.source # r.prior /\ r.source = r.target
        /\ r.variable = r.bound /\ r.measured = r.content
        /\ r.requested = r.effective /\ r.values = r.proposed
        /\ r.route = "evaluate" /\ r.effects = <<"bind", "run">> /\ r.receipt = r.body

\* Test or application intent is supplied separately. A locally legal refusal
\* cannot satisfy a request for one saved measurement or one fresh comparison.
ReferenceGoal(e) ==
    e.expectedReference = "none" \/
      /\ e.phase = "done" /\ e.visible /\ e.outcome # "needs_input"
      /\ e.rawReads = {} /\ Cardinality(e.replacements \cup e.resolutions) = 1
      /\ \E r \in e.replacements \cup e.resolutions :
          /\ e.selectedCalculations = {r.node}
          /\ IF e.expectedReference = "replacement" THEN r \in e.replacements
             ELSE IF r \in e.replacements THEN FALSE
             ELSE r.matched /\ r.reused = (e.expectedReference = "recall")
                  /\ r.repeated = (e.expectedReference = "refresh")
          /\ \E link \in e.cited : link[1] = r.node /\ link \in e.products

\* Check the independent goal only at the last event. One cited product
\* must satisfy all facts. Never pool fragments across results or inputs.
ObservationGoal(e) ==
    LET g == e.observationGoal
    IN IF ~g.enabled THEN TRUE
       ELSE /\ e.phase = "done" /\ e.visible /\ e.outcome # "needs_input"
            /\ g.requested = g.instruction
            /\ IF g.independent
               THEN e.outcome = "complete" /\ e.repairStage # "held"
                    /\ e.reads = 0 /\ e.products = {} /\ e.cited = {} /\ e.history = {}
                    /\ \A n \in 2..Len(Rows) : Rows[n].starts = {}
               ELSE /\ g.source # 0 /\ Len(g.required) > 0
                    /\ \E p \in g.observations :
                          /\ <<p[1],p[2]>> \in (e.products \cap e.cited)
                          /\ p[3] = g.source /\ p[4] = g.source
                          /\ p[5] = p[6] /\ p[7] = g.required

PublicationGoal(e) ==
    LET g == e.publicationGoal
    IN IF ~g.enabled THEN TRUE
       ELSE e.phase = "done" /\ e.visible /\ g.count = 1 /\ g.published # 0 /\ g.published = g.delivered

\* A terminal selection is frozen before starting the action. Only the
\* current result of that action may replace another interpretation call.
ReportDue(p) ==
    IF p.kind # "observed" THEN FALSE
    ELSE /\ p.phase = "active" /\ p.reportAlone /\ p.checked
         /\ p.ticket = 0 /\ ~p.pending /\ Cardinality(p.reports) = 1
         /\ \E r \in p.reports :
              /\ r[3] \in p.settled /\ r[2] \in p.reportTools
              /\ \E o \in p.received : o.node = r[1] /\ o.req = r[3]
              /\ \E link \in p.products : link[1] = r[1]

Report(p, e) ==
    /\ (Renew(e) => e.reports = {})
    /\ (~Renew(e) => p.reports \subseteq e.reports)
    /\ \A r \in e.reports \ p.reports :
          /\ e.kind = "decision" /\ e.checked /\ r[2] \in e.reportTools
          /\ \E s \in e.starts : s.direct /\ <<s.node, s.tool, s.req>> = r
    /\ (ReportDue(p) => e.kind \notin {"model_claim", "dispatch"})
    /\ IF e.kind \in Bookkeeping THEN ~e.reportDelivery
       ELSE IF e.reportDelivery \/ e.reportReceipt # 0 \/ (ReportDue(p) /\ e.kind = "delivery")
            THEN /\ ReportDue(p) /\ e.kind = "delivery" /\ e.reportDelivery
                 /\ e.graph = p.graph /\ e.review = <<"reported", 0, 0, 0, FALSE>>
                 /\ e.cited = p.products /\ e.limits = {}
                 /\ \E r \in p.reports :
                       /\ e.reportReceipt = r[1]
                       /\ (r[2] \in e.measurementTools =>
                            \E m \in e.resolutions \cup e.replacements : m.node = r[1])
            ELSE TRUE

\* A host-selected output starts at the first instruction. Later messages
\* may replace the task. They cannot reuse its permit to publish.
Output(p, e) ==
    /\ (e.kind # "instruction" => e.outputNode = p.outputNode /\ e.outputSeal = p.outputSeal)
    /\ IF e.outputNode = 0
       THEN e.outputSeal = 0 /\ ~e.outputComplete /\ ~e.outputLimited
       ELSE /\ (e.kind = "instruction" => p.phase = "new")
            /\ e.checked /\ e.outputSource /\ e.outputInstructions = 1
            /\ e.models = 0 /\ e.ticket = 0 /\ e.reports = {} /\ e.blocked = {}
            /\ e.outputReads = e.outputHosts /\ e.outputNode \in e.outputReads
            /\ Cardinality(e.outputReads) <= e.maxReads
            /\ e.intervals = {<<0, e.outputEnd>>} /\ Cardinality(e.outputTasks) = 1
            /\ e.rules = {<<k, e.outputNode, e.rev>> : k \in e.outputTasks}
            /\ IF e.kind # "delivery"
               THEN ~e.outputComplete /\ ~e.outputLimited
                    /\ (e.phase = "done" => e.kind \in Bookkeeping)
               ELSE /\ p.outputNode = e.outputNode /\ e.outputAuthor /\ p.graph = e.graph
                    /\ p.running = {} /\ p.ready = {} /\ p.owed = {} /\ ~p.pending
                    /\ IF \A r \in e.outputReads : <<r, e.rev>> \in e.confirmed
                       THEN /\ e.outputComplete /\ ~e.outputLimited /\ e.outcome = "complete"
                            /\ e.review = <<"complete", 1, 1, 1, TRUE>> /\ e.limits = {}
                            /\ e.cited = {c \in p.products : c[1] = p.outputNode} /\ Cardinality(e.cited) = 1
                            /\ (e.bound => e.measures = e.cited)
                       ELSE /\ ~e.outputComplete /\ e.outputLimited /\ e.outcome = "limited"
                            /\ e.limits # {} /\ e.cited = {} /\ e.outputNotice

\* A refusal can point to a saved result or an unexecuted choice, never
\* both. The visible notice has no result references and issues no work.
RecoveryHint(e) ==
    IF ~e.hintPolicy \/ e.kind \in Bookkeeping THEN TRUE
    ELSE LET idle == e.repairStage = "held" /\ e.hintIdle /\ e.blocked = {}
                     /\ ~e.pending /\ e.exitMark = 0
         IN /\ e.hintPending = (idle /\ e.hintOffered /\ ~e.hintSaved)
            /\ e.hintPrevious = (idle /\ e.hintSaved /\ ~e.hintOffered)
            /\ (e.hintPending \/ e.hintPrevious =>
                  e.kind = "delivery" /\ e.hintHost /\ e.outcome = "limited"
                  /\ e.cited = {} /\ e.products = {} /\ e.starts = {})

Stage(p) ==
    IF p.ticket = 0 THEN "none"
    ELSE IF p.withdrawn THEN "withdrawn"
    ELSE IF p.permit THEN "permitted"
    ELSE IF p.holder = 0 THEN "unknown"
    ELSE IF p.queue # 0 THEN "queued" ELSE "claimed"

ExitRecord(p, e) ==
    IF e.kind \in {"interrupted", "model_timeout"} THEN
       /\ e.lostOwner = p.owner /\ e.lostAt = p.seq /\ e.lostTicket = p.fullTicket
       /\ e.lostStage = Stage(p) /\ e.graph = p.graph /\ e.running = p.running
       /\ e.reason \in {"failed", "cancelled", "timeout", "cleanup_unconfirmed"}
       /\ (e.kind = "model_timeout" =>
           /\ p.checked /\ e.reason = "timeout" /\ e.lostStage = "permitted"
           /\ p.owed = {} /\ p.blocked = {} /\ ~p.pending /\ ~p.changed
           /\ e.outcome = "limited" /\ e.cited # {} /\ e.cited \subseteq p.products)
    ELSE IF e.kind = "instruction" THEN e.exitMark = 0
    ELSE e.exitMark = p.exitMark

Check(i) ==
    LET p == Rows[i]
        e == Rows[i+1]
    IN IF e.seq # i \/ ~Life(p, e) THEN "Lifecycle"
       ELSE IF ~Budgets(p, e) THEN "Budget"
       ELSE IF ~Ticket(p, e) THEN "Ticket"
       ELSE IF ~PlanCheck(p, e) THEN "Planning"
       ELSE IF ~Recovery(p, e) THEN "Recovery"
       ELSE IF ~RecoveryHint(e) THEN "RecoveryHint"
       ELSE IF ~Dispatch(p, e) THEN "Dispatch"
       ELSE IF ~Retry(p, e) THEN "Retry"
       ELSE IF ~RangeRead(p, e) THEN "RangeRead"
       ELSE IF ~Receipt(p, e) THEN "Receipt"
       ELSE IF ~Delivery(p, e) THEN "Delivery"
       ELSE IF ~Assessment(e) THEN "Assessment"
       ELSE IF ~Questions(e) THEN "Questions"
       ELSE IF ~Scope(e) THEN "Scope"
       ELSE IF ~Output(p, e) THEN "Output"
       ELSE IF ~Draft(e) THEN "Draft"
       ELSE IF ~Guidance(e) THEN "Guidance"
       ELSE IF ~Staging(e) THEN "Staging"
       ELSE IF ~ScopeChoice(e) THEN "ScopeChoice"
       ELSE IF ~Replacement(e) THEN "Replacement"
       ELSE IF ~ShowSaved(e) THEN "ShowSaved"
       ELSE IF ~Reference(e) THEN "Reference"
       ELSE IF ~Report(p, e) THEN "Report"
       ELSE IF ~Material(e) THEN "Material"
       ELSE IF e.progress.enabled /\ (~Handoff(e.progress) \/ ~e.progress.prose) THEN "Handoff"
       ELSE IF ~ExitRecord(p, e) THEN "Interruption"
       ELSE IF Closed /\ (i+1 = Len(Rows)) /\ ~ReferenceGoal(e) THEN "ReferenceGoal"
       ELSE IF Closed /\ (i+1 = Len(Rows)) /\ ~ObservationGoal(e) THEN "ObservationGoal"
       ELSE IF Closed /\ (i+1 = Len(Rows)) /\ ~PublicationGoal(e) THEN "PublicationGoal"
       ELSE IF Closed /\ (i+1 = Len(Rows)) /\ e.phase = "active" THEN "Unfinished"
       ELSE "OK"

\* Always consume the next event, including a bad one. A disabled Next
\* action must never turn a truncated validation into a successful result.
Init == pos = 0 /\ fault = "OK" /\ planUsed = FALSE
Next == IF pos+1 < Len(Rows)
        THEN pos' = pos+1 /\ fault' = Check(pos+1)
             /\ planUsed' = NewPlan(Rows[pos+1], Rows[pos+2])
        ELSE UNCHANGED vars
Conforms == fault = "OK"
=============================================================================
