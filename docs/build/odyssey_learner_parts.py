# Helpers and section content for Odyssey learner
from odyssey_diagrams import (
    svg_pareto_intro, svg_landscape_three, svg_exponential_search,
    svg_serverless_shuffle, svg_cold_start_s3, svg_neighbor_confined,
    svg_incremental_search, svg_pareto_frontier_detail, svg_worker_time,
    svg_hybrid_timeline, svg_operators_flow, svg_pipeline_flow,
    svg_eval_bars, svg_search_space_bars, svg_q4_stages,
    svg_comparison_matrix, svg_h5_alignment, svg_worker_lambda_thread,
    svg_datafusion_arch, svg_parquet_arrow, svg_s3_query_flow,
    svg_object_store_ops, svg_parquet_footer_detail, svg_sql_query_timeline,
    svg_datafusion_odyssey_stack,
)
def t(label, means, example):
    return (
        f'<span class="term" tabindex="0" role="button" aria-label="{label}: hover for definition">'
        f'<span class="term-label">{label}</span>'
        f'<span class="term-tip"><strong>Means:</strong> {means}<br><strong>Example:</strong> {example}</span></span>'
    )

def eli5(text):
    return f'''<div class="eli5">
  <div class="eli5-header">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#D97706" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9h.01M15 9h.01"/></svg>
    Explain like I&apos;m 5
  </div>
  <p>{text}</p>
</div>'''

def exbox(title, html):
    return f'''<div class="example-box">
  <div class="example-label">Concrete example</div>
  <h4>{title}</h4>
  {html}
</div>'''

def recap(title, html):
    return f'''<div class="callout success">
  <div class="callout-icon"><svg viewBox="0 0 24 24" fill="none" stroke="#16A34A" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg></div>
  <div><strong>{title}</strong>{html}</div>
</div>'''

def plain(title, html):
    return f'''<div class="callout warning">
  <div class="callout-icon"><svg viewBox="0 0 24 24" fill="none" stroke="#D97706" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg></div>
  <div><strong>{title}</strong>{html}</div>
</div>'''

def answerbox(title, html):
    return f'''<div class="check-box" style="margin-top:12px">
  <h4>{title}</h4>
  {html}
</div>'''

# Shorthand terms used across sections
PARETO = t("Pareto-optimal", "No other plan is both cheaper AND faster. You trade money for speed along a curve of best choices.", "Lunch A: 5 min, $12. Lunch B: 8 min, $8. Lunch C: 7 min, $10. C is NOT Pareto-optimal because B is cheaper and faster.")
STAGE = t("Stage", "One step of the query pipeline: read tables (scan), combine tables (join), or summarize (aggregation). Each stage gets its own Lambda settings.", "Stage 1: 200 workers scan orders. Stage 2: 50 workers join orders to customers. Stage 3: 1 worker counts results.")
WORKER = t("Worker", "One parallel unit doing a slice of a query stage. In Odyssey on Lambda, one worker is usually one Lambda invocation processing one partition of data.", "Scanning 800 GB with 200 workers: each worker (Lambda) reads and filters ~4 GB of Parquet, writes one output partition to S3.")
LAMBDA = t("AWS Lambda", "Amazon's serverless compute service: you upload a function, AWS runs it on demand in a short-lived container, then bills per millisecond of memory x time.", "A 4 GB Lambda runs for 30 seconds to join one partition. You pay for that burst, then the container may disappear (stateless).")
THREAD = t("Thread", "A lightweight parallel path inside one process, sharing the same memory. Multiple threads can use multiple CPU cores within a single worker.", "One Lambda with 2 cores might run 2 threads: thread A decompresses rows while thread B applies a filter. Still counts as 1 worker, 1 Lambda bill.")
CORE = t("CPU core", "A physical or virtual processor. Lambda memory size maps to a whole number of cores (~1770 MB per core on AWS).", "Odyssey picks 3540 MB memory so the Lambda gets 2 cores; heuristic H4 splits partitions evenly across those cores.")
PLAN = t("Query plan", "The full recipe: which operators run in what order, how many Lambdas per step, how big each Lambda is, and where intermediate data is stored.", "Q4 plan: Stage1=800 small Lambdas scan lineitem, Stage2=120 medium Lambdas join, Stage3=10 Lambdas aggregate, using S3 Standard then S3 One Zone.")
COLD = t("Cold start", "Extra delay when AWS must boot a fresh Lambda container instead of reusing a warm one.", "First pizza order at a new shop: oven preheat adds 30 sec. Reorders from same oven: fast. Cold start = preheat delay.")
QaaS = t("QaaS", "Query-as-a-Service: run SQL on cloud data without managing servers. You get results + a bill, but not much control.", "AWS Athena: you write SELECT ... FROM s3://bucket/, Athena runs it, charges by data scanned.")
CARD = t("Cardinality", "How much data a stage expects to read or produce. Bigger cardinality usually needs more workers or memory.", "Scanning 1 TB of orders = high cardinality. Filtering to 1 GB of last-week orders = lower cardinality after filter.")
KNEE = t("Knee point", "The sweet-spot plan on the Pareto curve: best balance of cost and speed, not the absolute fastest or cheapest.", "On a speed-vs-price chart, the knee is where paying a bit more stops buying you much extra speed.")
IPE = t("IPE", "Intelligent Plan Explorer: Odyssey's algorithm that searches plan space stage-by-stage and keeps only Pareto-optimal options.", "Like planning a road trip stop-by-stop: after picking hotels for night 1, only keep route options that aren't strictly worse before picking night 2.")
JIT = t("JIT compilation", "Generate optimized machine code for operators at query time. Faster to run, but compiling takes time upfront.", "Interpreted = reading a recipe step-by-step. JIT = rewriting the recipe into a faster cheat sheet before cooking.")
AGNOSTIC = t("Query-agnostic", "One cost model calibrated once works for any SQL query, without re-profiling each new query.", "A gas mileage chart based on car weight works for any trip length, without test-driving every route first.")
THROTTLE = t("S3 throttling", "Amazon S3 slows down when too many Lambdas read/write at once, causing stragglers.", "1000 people trying to download the same file simultaneously: some get it fast, some wait in a queue.")
PARTITION = t("Partition", "A chunk of intermediate data written by one group of workers, read by the next stage.", "Stage 1 writes 500 partition files to S3. Stage 2 assigns one Lambda per partition to join locally.")
SF = t("Scale factor (SF)", "TPC-H benchmark knob for dataset size. SF1000 means about 1 TB total data.", "SF100 = 100 GB, SF1000 = 1 TB, SF10000 = 10 TB for the same query shapes.")
ATHENA = t("AWS Athena", "Managed Presto-on-S3 QaaS; charges primarily by data scanned.", "Scan 500 GB => billed ~500 GB; intermediate shuffle cost hidden from user pricing.")
DITTO = t("Ditto", "Prior system with query-specific profiling; user must supply total worker count W.", "You tell Ditto 'use 542 workers total'; it splits across stages. It can't pick W or worker sizes automatically.")
NEIGHBOR = t("Neighbor-confined", "Worker count and storage type in stage i mainly affect only stages i-1 and i+1, not the whole pipeline.", "If stage 2 needs 500 workers, stage 1 must produce ~500 partitions - but stage 4's worker size doesn't care about stage 2's memory pick.")
STAGE_CONF = t("Stage-confined", "Worker memory/CPU in one stage doesn't change how many workers the next stage needs.", "Stage 1 uses 8 GB Lambdas vs 2 GB - output row count is the same; stage 2 still needs the same number of workers for that data volume.")
STOCK = t("Stock planner", "Off-the-shelf logical planner (HyperDB) that orders operators and estimates data sizes - not serverless-specific.", "HyperDB says: scan orders, scan customers, hash-join, aggregate - and estimates 800 GB after scan.")
INTERP = t("Interpreted execution", "Run generic operator code immediately without compiling. Slower per row, zero compile wait.", "Like following a recipe card line-by-line - start cooking instantly.")
VM = t("VM cluster", "A fixed pool of virtual machines running a database engine 24/7. You pay even when idle.", "A Spark cluster with 20 nodes always on: great at 9am Monday, expensive at 3am Sunday.")
FaaS = t("FaaS", "Function-as-a-Service: run short-lived code snippets (functions) that scale automatically.", "AWS Lambda, Google Cloud Functions - upload a function, cloud invokes it per request.")
ARROW = t("Apache Arrow", "In-memory columnar format: each column is a contiguous array. DataFusion processes queries as Arrow RecordBatches.", "After reading Parquet from S3, bytes decode into Arrow columns that filter/join kernels run on directly.")
PARQUET = t("Apache Parquet", "On-disk columnar file format: data grouped into row groups and column chunks with footer metadata for pruning.", "TPC-H tables in Odyssey eval are GZIP Parquet on S3; each Lambda reads one partition file.")
DATAFUSION = t("Apache DataFusion", "Embeddable Rust SQL query engine over Arrow. Parses SQL, optimizes plans, reads Parquet/CSV/JSON via TableProvider.", "Like a database core you can embed: SessionContext.sql() on local or S3 paths.")
OBJECT_STORE = t("Object store", "Abstraction for remote files (S3, GCS, Azure). DataFusion uses the object_store crate for byte-range GET/PUT instead of local disk.", "register_object_store('s3://', AmazonS3(...)) lets DataFusion pull Parquet footer + column chunks from S3.")
TABLE_PROVIDER = t("TableProvider", "DataFusion trait for a queryable table: exposes schema and returns an ExecutionPlan when scanned.", "ListingTable is the built-in provider for Parquet directories on S3 or local paths.")
SESSION_CTX = t("SessionContext", "DataFusion entry point: holds catalog, config, registered tables, and object stores for one query session.", "ctx = SessionContext(); ctx.register_parquet('t', 's3://bucket/path/'); ctx.sql('SELECT ...')")
LOGICAL_PLAN = t("LogicalPlan", "Tree of relational operators (scan, filter, join, aggregate) before execution details are chosen.", "SQL becomes LogicalPlan first; optimizer rewrites it before physical planning.")
EXEC_PLAN = t("ExecutionPlan", "Physical operator tree that actually runs: ParquetExec, FilterExec, HashJoinExec, etc.", "TableProvider.scan() returns the leaf ExecutionPlan; parent nodes combine child batches.")
LISTING_TABLE = t("ListingTable", "Built-in TableProvider that discovers Parquet/CSV/JSON files under a path (local or s3://).", "register_parquet('lineitem', 's3://bucket/tpch/lineitem/') creates a ListingTable under the hood.")
RECORD_BATCH = t("RecordBatch", "One chunk of Arrow data: a set of column arrays with the same row count.", "A scan streams many RecordBatches; each batch might be 8192 rows.")
ROW_GROUP = t("Row group", "Horizontal partition inside a Parquet file; each row group has column chunks for every column.", "File with 1M rows might have 10 row groups of 100k rows each.")
PUSHDOWN = t("Predicate pushdown", "Optimizer moves filters closer to the data source so fewer bytes are read.", "WHERE shipdate < '1998-09-02' pushed into ParquetExec skips row groups whose stats prove no match.")
LIST_OP = t("LIST operation", "Object store API call to discover file paths under a prefix (like ls on a bucket folder).", "ListingTable LISTs s3://bucket/tpch/lineitem/ to find all .parquet files before planning.")

def section_start():
    return f'''
        <nav class="breadcrumb"><a href="#start">Learner</a> <span style="color:#D1D5DB">/</span> Odyssey Paper</nav>
        <div class="learn-hint">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>
          <span><strong>Tip:</strong> Hover (or tap) any <span class="term-demo">dashed blue term</span> for a plain-English definition + example. Every section has an ELI5 box.</span>
        </div>

        <section id="start">
          <div class="hero-meta">
            <span class="badge">Paper Guide</span>
            <span class="badge green">University of Edinburgh</span>
            <span class="badge purple">Examples + ELI5 on every page</span>
          </div>
          <h1>Odyssey: Serverless Query Processing Explained</h1>
          <p>Interactive learner for the Odyssey paper. Built for fast, deep understanding with real examples at every step.</p>
          {eli5("Imagine you ask a cloud computer a big question about huge tables. Odyssey is the smart helper that tries many ways to answer (how many tiny workers? how big? where to store temp results?), picks the best trade-offs between <strong>speed</strong> and <strong>money</strong>, then actually runs the job for you.")}
          <div class="callout info">
            <div class="callout-icon"><svg viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg></div>
            <div><strong>One sentence:</strong> Odyssey finds {PARETO} cost/latency {PLAN}s for SQL on {LAMBDA}, then executes them - no hand-tuned plans or per-query profiling.</div>
          </div>
          {exbox("Real numbers from the paper (TPC-H Query 4, 1 TB)", "<ul><li><strong>1,000,000+</strong> possible serverless plans after discretization</li><li><strong>50x</strong> difference between fastest and slowest plan latency</li><li><strong>1000x</strong> difference between cheapest and most expensive plan</li><li>Odyssey planning takes <strong>&lt;5%</strong> of total query time (max <strong>713 ms</strong> on hardest query Q9)</li></ul>")}
          <div class="hero-grid">
            <div class="stat-card"><div class="num">1M+</div><div class="label">Plans (Q4, 1TB)</div></div>
            <div class="stat-card"><div class="num">50x</div><div class="label">Latency spread</div></div>
            <div class="stat-card"><div class="num">1000x</div><div class="label">Cost spread</div></div>
            <div class="stat-card"><div class="num">&lt;713ms</div><div class="label">Max planning time</div></div>
          </div>
          {svg_pareto_intro()}
        </section>'''

def section_foundations():
    return f'''
        <section id="foundations">
          <h2>Building Blocks: {WORKER}, {LAMBDA}, and {THREAD}</h2>
          <p>Before diving into planning and cost models, three words appear constantly. They sound similar but mean different levels of parallelism.</p>
          {eli5("A <strong>worker</strong> is one helper doing one chunk of homework. A <strong>Lambda</strong> is the temporary desk AWS gives that helper (pay per minute, desk vanishes when done). A <strong>thread</strong> is like the helper using both hands at once on the same desk - still one helper, one desk, but faster inside.")}
          <table class="docs-table">
            <thead><tr><th>Concept</th><th>What it is</th><th>Scope</th><th>Odyssey cares because...</th></tr></thead>
            <tbody>
              <tr><td><strong>{WORKER}</strong></td><td>Parallel unit for a slice of data in one {STAGE}</td><td>Across the cluster (many workers per stage)</td><td>Planner picks <em>how many</em> workers (10 vs 1000) - huge cost/latency impact</td></tr>
              <tr><td><strong>{LAMBDA}</strong></td><td>AWS container that runs your operator code</td><td>One invocation = usually one worker</td><td>Worker memory picks Lambda size (GB, {CORE}s); you pay per Lambda-second</td></tr>
              <tr><td><strong>{THREAD}</strong></td><td>Parallel path inside one process</td><td>Inside one worker / one Lambda</td><td>More {CORE}s => engine uses threads internally; Odyssey aligns partitions to cores (H4)</td></tr>
            </tbody>
          </table>
          {svg_worker_lambda_thread()}
          {exbox("Same query stage, three levels", f"<p><strong>Stage:</strong> join orders to customers on 400 GB intermediate data.</p><ul><li><strong>200 {WORKER}s</strong> = 200 {LAMBDA} invocations, each handling ~2 GB</li><li>Each {LAMBDA} has <strong>4 GB RAM</strong> = <strong>2 {CORE}s</strong> (heuristic H3)</li><li>Inside each {LAMBDA}, the engine may use <strong>2 {THREAD}s</strong> (one per core) to decompress Parquet and probe the hash table in parallel</li><li><strong>Bill:</strong> 200 Lambdas x 30 sec x 4 GB - not 200 x 2 threads separately</li></ul>")}
          {exbox("Common mix-ups", f"<ul><li><strong>'1000 threads'</strong> in a VM database often means 1000 OS threads on fixed machines. In Odyssey papers, <strong>'1000 workers'</strong> usually means <strong>1000 Lambdas</strong>.</li><li><strong>More workers</strong> speeds up a stage until {THROTTLE} or coordination overhead hurts (diminishing returns).</li><li><strong>More threads per worker</strong> helps only until you run out of {CORE}s in that Lambda - you cannot assign 8 threads to a 2-core Lambda and expect 8x speed.</li><li><strong>Lambda is not the query</strong> - it is the runtime box. The {PLAN} decides how many boxes and how big each one is.</li></ul>")}
          <div class="callout info">
            <div class="callout-icon"><svg viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg></div>
            <div><strong>Memory hook:</strong> {WORKER} count = horizontal scale (many Lambdas). {THREAD} count = vertical scale (inside one Lambda). Odyssey's {PLAN} optimizes the horizontal choice per {STAGE}; heuristics H3-H4 handle vertical alignment to {CORE}s.</div>
          </div>
        </section>'''

def section_landscape():
    return f'''
        <section id="landscape">
          <h2>The Landscape</h2>
          <p>Before Odyssey, teams picked among three imperfect options. Odyssey fills the gap: automatic planning <em>and</em> execution for serverless SQL.</p>
          {eli5("You can cook dinner three ways: buy a permanent giant kitchen (VMs), order mystery takeout where you don't know price or wait time (QaaS), or hire chefs on demand who forget everything between dishes and share one fridge (serverless). Odyssey picks the best chef team layout for your recipe.")}
          <table class="docs-table">
            <thead><tr><th>Approach</th><th>Everyday analogy</th><th>Example</th><th>Problem</th></tr></thead>
            <tbody>
              <tr><td><strong>{VM}</strong></td><td>Own a restaurant kitchen</td><td>Spark cluster on EC2</td><td>Slow to add stoves; pay rent when closed</td></tr>
              <tr><td><strong>{QaaS}</strong> (Athena)</td><td>Mystery takeout menu</td><td>SELECT on S3, pay per TB scanned</td><td>Can't predict bill or runtime</td></tr>
              <tr><td><strong>{FaaS}</strong> / {LAMBDA}</td><td>On-demand chefs + shared fridge (S3)</td><td>1000 Lambdas scan Parquet files</td><td>Need a plan: how many chefs per step?</td></tr>
            </tbody>
          </table>
          {svg_landscape_three()}
          {exbox("Why prior serverless papers weren't enough", f"<p><strong>Starling / Lambada:</strong> great engines, but someone hand-wrote the {PLAN}. Like having a fast car with no GPS.</p><p><strong>Ditto:</strong> has a planner, but must <em>profile each query first</em> (run experiments to learn its behavior). Odyssey uses one {AGNOSTIC} model for all queries.</p>")}
        </section>'''

def section_problem():
    return f'''
        <section id="problem">
          <h2>The Core Problem</h2>
          {eli5("Picking how to run a query on Lambda is like planning a group project with millions of choices (team size, desk size, how to split papers). Pick wrong and it costs 1000 times more or takes 50 times longer. Odyssey tries to try the smart choices quickly, not all millions.")}
          <h3 id="problem-space">Challenge 1: Gigantic search space</h3>
          <p>Each {STAGE} chooses: {WORKER} count, {WORKER} memory/{CORE}s, {PARTITION} count, storage type. Multiply across stages = exponential blow-up.</p>
          {svg_exponential_search()}
          {exbox("Toy example: 2-stage query", f"<p>Stage 1: pick {WORKER}s {{10, 100, 1000}} x memory {{2GB, 8GB}} x storage {{Standard, OneZone}} = <strong>12</strong> options.</p><p>Stage 2: same = <strong>12</strong> options.</p><p>Total combined plans = 12 x 12 = <strong>144</strong>. Real TPC-H Q4 on 1 TB: <strong>1,000,000+</strong>. Ten-stage query: <strong>billions</strong>.</p>")}
          <h3 id="problem-arbitrary">Challenge 2: Arbitrary queries</h3>
          <p>Cloud users submit ad-hoc SQL on unknown dataset sizes. Re-profiling every query (Ditto-style) doesn't scale. Need {AGNOSTIC} estimates + {JIT} vs interpreted choice.</p>
          {exbox("Why profiling fails in practice", "<p>New analyst runs: <code>SELECT ... FROM sales_2024 JOIN customers ...</code> on Tuesday.</p><p>Profiling approach: run the query multiple times Monday to learn costs. <strong>Impractical</strong> - you don't know tomorrow's query or dataset size in advance.</p><p>Odyssey: offline calibration once, then estimates any query from cardinality + operator type.</p>")}
          <h3 id="problem-variability">Challenge 3: Runtime variability</h3>
          <div class="diagram-grid">
            {svg_serverless_shuffle()}
            {svg_cold_start_s3()}
          </div>
          {exbox("Cold start + S3 in plain numbers", f"<ul><li>{COLD}: ignoring it causes <strong>&gt;35%</strong> latency prediction error</li><li>{THROTTLE}: ignoring it causes <strong>&gt;40%</strong> latency error</li><li>Together ignored: plans can be <strong>2x more expensive</strong> than reality-aware planning</li><li>Example: Q9 knee plan uses <strong>1506</strong> workers; <strong>44</strong> hit cold starts - if model ignores cold starts, it underestimates time</li></ul>")}
        </section>'''

def section_architecture():
    return f'''
        <section id="architecture">
          <h2>Architecture</h2>
          {eli5("Odyssey has three friends: a <strong>planner</strong> who picks the best team setup, a <strong>calculator</strong> who guesses time and money without running the job, and a <strong>runner</strong> who actually does the work smartly (start simple, upgrade to faster code while working).")}
          <div class="comp-grid">
            <div class="comp-box"><h4>SL Planner ({IPE})</h4><p>Explores configs, keeps {PARETO} plans using heuristics H1-H5 + Incremental Pareto Boundary Search.</p></div>
            <div class="comp-box"><h4>SL Cost Model</h4><p>{AGNOSTIC} time + money; models {COLD} and {THROTTLE}.</p></div>
            <div class="comp-box"><h4>SL Execution Engine</h4><p>Hybrid interpreted + {JIT}; optimized scan/join/agg on {LAMBDA} + S3.</p></div>
          </div>
          {exbox("Walkthrough: TPC-H Q4 arrives", f"<ol><li>{STOCK} outputs 3 {STAGE}s: filtered scans, join, aggregation + {CARD} estimates</li><li>{IPE} tries ~1000 serverless configs, cost model scores each</li><li>User picks {KNEE} point on Pareto curve (or 'fastest')</li><li>Engine runs Stage 1 interpreted while compiling Stage 2-3 in background</li><li>Results returned; total planning ~400-700 ms</li></ol>")}
          <svg class="arch-svg" viewBox="0 0 720 200" xmlns="http://www.w3.org/2000/svg">
            <rect x="20" y="70" width="100" height="60" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
            <text x="70" y="105" text-anchor="middle" font-size="12" font-weight="600" fill="#1F2937">SQL</text>
            <path d="M120 100 H155" stroke="#2563EB" stroke-width="2"/>
            <rect x="155" y="60" width="110" height="80" rx="8" fill="#FFF" stroke="#2563EB"/>
            <text x="210" y="92" text-anchor="middle" font-size="11" font-weight="700" fill="#2563EB">Stock Planner</text>
            <text x="210" y="110" text-anchor="middle" font-size="9" fill="#6B7280">logical plan</text>
            <path d="M265 100 H300" stroke="#2563EB" stroke-width="2"/>
            <rect x="300" y="45" width="130" height="110" rx="10" fill="#2563EB"/>
            <text x="365" y="78" text-anchor="middle" font-size="12" font-weight="700" fill="#FFF">IPE + Cost</text>
            <text x="365" y="98" text-anchor="middle" font-size="9" fill="#BFDBFE">Pareto frontier</text>
            <circle cx="365" cy="125" r="5" fill="#34C759"><animate attributeName="opacity" values="1;0.3;1" dur="2s" repeatCount="indefinite"/></circle>
            <path d="M430 100 H465" stroke="#2563EB" stroke-width="2"/>
            <rect x="465" y="60" width="110" height="80" rx="8" fill="#FFF" stroke="#16A34A"/>
            <text x="520" y="98" text-anchor="middle" font-size="11" font-weight="700" fill="#16A34A">Engine</text>
            <text x="520" y="116" text-anchor="middle" font-size="9" fill="#6B7280">Lambda + S3</text>
            <rect x="180" y="160" width="360" height="30" rx="6" fill="#F9FAFB" stroke="#E5E7EB"/>
            <text x="360" y="180" text-anchor="middle" font-size="10" fill="#6B7280">Example: Stage1 800 workers scan, Stage2 120 join, Stage3 10 aggregate</text>
          </svg>
          {svg_q4_stages()}
        </section>'''

def section_planner():
    return f'''
        <section id="planner">
          <h2>SL Planner</h2>
          {eli5("The planner is like packing for a multi-city trip. Instead of trying every suitcase x flight x hotel combo for 10 cities (impossible), it picks good options city-by-city and throws away trips that are strictly worse (more expensive AND slower).")}
          <p>For <em>n</em> {STAGE}s, each config picks (w, m, p, s): workers, memory/cores, partitions, storage. Total space grows exponentially.</p>
          <h3 id="planner-insights">Two key insights (why search is tractable)</h3>
          <ul>
            <li><strong>{STAGE_CONF}:</strong> bigger Lambda in stage 2 doesn't change optimal worker <em>count</em> in stage 3.</li>
            <li><strong>{NEIGHBOR}:</strong> worker count in stage 2 forces stage 1 output {PARTITION}s and stage 3 input shape - but not stage 5 directly.</li>
          </ul>
          {svg_neighbor_confined()}
          {exbox("Neighbor-confined intuition", "<p>Stage 2 wants <strong>500</strong> workers. Then stage 1 should write <strong>500</strong> partition files (heuristic H5). Stage 3 worker memory (2 GB vs 8 GB) doesn't change that 500 number - only how fast each stage-3 Lambda processes its partition.</p>")}
          {svg_h5_alignment()}
          <h3 id="planner-heuristics">Heuristics H1-H5 (with examples)</h3>
          <table class="docs-table">
            <thead><tr><th>Rule</th><th>What it does</th><th>Example</th></tr></thead>
            <tbody>
              <tr><td>H1 {CARD} bounds</td><td>Cap workers so each has enough (but not too much) data</td><td>100 GB stage, min 1 GB/worker => at most ~100 workers</td></tr>
              <tr><td>H2 Exponential sample</td><td>Try 10, 20, 40, 80... workers not every integer</td><td>Try 50, 100, 200 instead of 50,51,52...999</td></tr>
              <tr><td>H3 Integral cores</td><td>Lambda memory maps to whole CPU cores (~1770 MB/core)</td><td>Pick 3540 MB = 2 cores, not 1.5 cores</td></tr>
              <tr><td>H4 Core-aligned data</td><td>Each core gets equal work</td><td>4-core Lambda gets 8 partitions (2 per core), not 7</td></tr>
              <tr><td>H5 Partition alignment</td><td>Partitions out of stage i = workers in stage i+1</td><td>Stage 1 writes 200 files; stage 2 uses 200 Lambdas</td></tr>
            </tbody>
          </table>
          <h3 id="planner-algorithm">Incremental Pareto Boundary Search</h3>
          <div class="diagram-grid">
            {svg_incremental_search()}
            {svg_pareto_frontier_detail()}
          </div>
          {svg_search_space_bars()}
          {exbox("Exhaustive vs Incremental (paper Section 7.4.1)", f"<p><strong>Exhaustive:</strong> 10 {STAGE}s => <strong>10 billion+</strong> configs, out of memory on EC2.</p><p><strong>Incremental:</strong> prune after each stage => stays ~<strong>1,000</strong> configs regardless of stage count. Same {PARETO} answers verified against exhaustive where feasible.</p>")}
          <div class="code-wrapper">
            <pre class="code-block"># Simplified Incremental Pareto Search
for each stage i from 1 to N:
  for each good plan from stage i-1:
    for each worker/storage option this stage:
      combine -> score with cost model
  keep only Pareto-optimal combos  # drop dominated plans
return Pareto set after stage N</pre>
            <button class="copy-btn" onclick="copyCode(this)">Copy</button>
          </div>
        </section>'''

def section_cost_model():
    return f'''
        <section id="cost-model">
          <h2>Cost Model</h2>
          {eli5("Before spending real money on Lambdas, Odyssey uses a pretend calculator trained on how fast Lambda and S3 usually behave - including bad days when ovens are cold or the fridge is crowded.")}
          <div class="tab-group">
            <div class="tabs">
              <button class="tab active" data-tab="tab-time">Time Model</button>
              <button class="tab" data-tab="tab-money">Money Model</button>
              <button class="tab" data-tab="tab-var">Variability</button>
            </div>
            <div id="tab-time" class="tab-panel active">
              <p>Per worker: <code>t = invoke + max(fetch, process) + write</code></p>
              {svg_worker_time()}
              {exbox(f"Time model example (one {WORKER} / one {LAMBDA})", f"<ul><li><strong>Invoke:</strong> 40 ms base + extra if &gt;1000 {WORKER}s (AWS scales 1000 Lambdas per 10 sec)</li><li><strong>Fetch:</strong> S3 latency + bandwidth (300 MB/s first 150 MB, then 70 MB/s)</li><li><strong>Process:</strong> decompress GZIP Parquet + run operator (scan/join) using {THREAD}s on available {CORE}s</li><li><strong>Write:</strong> compress + upload intermediate results to S3</li></ul>")}
            </div>
            <div id="tab-money" class="tab-panel">
              <p><code>cost_stage = cost_lambdas + cost_s3</code></p>
              {exbox("Money example", f"<p>Stage with <strong>200</strong> Lambdas, 4 GB, <strong>30 sec</strong> each:</p><ul><li>Lambda: 200 x (invocation fee + 30s x 4GB x $/GB-sec)</li><li>S3: 200 writes + 200 reads next stage + GB stored</li></ul><p>Odyssey sums all {STAGE}s for total query cost <em>before</em> execution.</p>")}
            </div>
            <div id="tab-var" class="tab-panel">
              {exbox("Why variability modeling matters (Q9, SF1K)", f"<p>Four model variants tested. Ignoring {COLD} + {THROTTLE}:</p><ul><li>Can pick configs <strong>2x more expensive</strong></li><li>Latency prediction error up to <strong>5x</strong></li></ul><p>Full model: latency error &lt;20% at {KNEE} point.</p>")}
            </div>
          </div>
        </section>'''

def section_execution():
    return f'''
        <section id="execution">
          <h2>Execution Engine</h2>
          {eli5("Start cooking with simple instructions while a helper writes a faster cheat sheet for later steps. By the time you finish chopping (scan), the cheat sheet for boiling (join) is ready - you never sit idle waiting for the writer.")}
          <p><strong>Hybrid:</strong> {INTERP} for early {STAGE}s; {JIT} for later ones - compile overlaps with execution.</p>
          <table class="docs-table">
            <thead><tr><th>Operator</th><th>What it does</th><th>Example optimization</th></tr></thead>
            <tbody>
              <tr><td>Scan</td><td>Read Parquet columns from S3</td><td>Read only columns needed; merge adjacent reads; limit concurrent S3 requests</td></tr>
              <tr><td>Join</td><td>Match rows on key</td><td>Hash-partition; one file per partition + metadata so next stage fetches only its slice</td></tr>
              <tr><td>Aggregation</td><td>COUNT/SUM/etc.</td><td>Partial sums on 500 Lambdas, one final Lambda merges 500 small results</td></tr>
            </tbody>
          </table>
          {svg_operators_flow()}
          {svg_hybrid_timeline()}
          {exbox("Hybrid timeline for short query Q4", "<p>T=0: Start interpreted scan (no compile wait).</p><p>T=0 to T=8s: While scan runs, compile+upload join and agg operators.</p><p>T=8s: Scan done; switch to compiled join - no stall.</p><p>For long queries, compile time is tiny vs execution; hybrid never hurts, helps short queries most.</p>")}
          <p><strong>Deployment:</strong> Shows {PARETO} curve like a menu: 'fast & pricey', '{KNEE}', 'slow & cheap'. User clicks or sets policy.</p>
        </section>'''

def section_pipeline():
    return f'''
        <section id="pipeline">
          <h2>End-to-End Pipeline</h2>
          {eli5("You hand in homework (SQL). Teacher outlines steps (logical plan). Counselor finds best study schedule (Pareto plans). You pick balanced vs cram vs slow-and-steady. Tutors execute the schedule on Lambda.")}
          {svg_pipeline_flow()}
          <div class="step"><div class="step-number">1</div><div class="step-content"><div class="step-title">Query arrives</div><p>SQL on S3 Parquet (e.g. TPC-H {SF}1000 = 1 TB).</p>{exbox("Sample query", "<code>SELECT o_orderpriority, count(*) FROM orders JOIN lineitem ON ... GROUP BY o_orderpriority</code> (TPC-H Q4 shape)")}</div></div>
          <div class="step"><div class="step-number">2</div><div class="step-content"><div class="step-title">Logical plan</div><p>HyperDB: operator order + {CARD} from sample stats.</p></div></div>
          <div class="step"><div class="step-number">3</div><div class="step-content"><div class="step-title">{IPE} + cost model</div><p>~1000 configs scored; {PARETO} frontier built in &lt;713 ms.</p></div></div>
          <div class="step"><div class="step-number">4</div><div class="step-content"><div class="step-title">User selects plan</div><p>{KNEE} or 'min latency' / 'min cost'.</p></div></div>
          <div class="step"><div class="step-number">5</div><div class="step-content"><div class="step-title">Hybrid execution</div><p>{LAMBDA} runs {PLAN}; results returned. Planning &lt;5% of end-to-end time.</p></div></div>
        </section>'''

def section_evaluation():
    return f'''
        <section id="evaluation">
          <h2>Evaluation</h2>
          {eli5("They ran lots of homework problems (TPC-H) on datasets from medium (100 GB) to huge (10 TB) and checked: does the calculator guess right? Is it faster/cheaper than Athena? Does planning stay quick?")}
          <p><strong>Setup:</strong> {LAMBDA} + S3 us-west-2, TPC-H queries, {SF} 100/1000/10000, vs AWS Athena (median of 3 runs).</p>
          {svg_eval_bars()}
          {exbox("Headline results you should remember", f"<ul><li><strong>Q4 @ 1 TB:</strong> predictions within 10% cost, 20% latency; slowest Pareto plan still <strong>30% faster & 40% cheaper</strong> than Athena</li><li><strong>All queries @ 1 TB:</strong> avg 5% cost / 15% latency error; beats Athena on latency except Q16</li><li><strong>10 TB Q4:</strong> Athena <strong>failed</strong>; on Q14 Odyssey up to <strong>7x faster, 1.8x cheaper</strong></li><li><strong>Planner:</strong> max 713 ms (Q9, 10 {STAGE}s); matches Athena planning 100-700 ms</li><li><strong>vs Ditto:</strong> same trade-offs without per-query profiling</li></ul>")}
          <table class="docs-table">
            <thead><tr><th>Experiment</th><th>Concrete outcome</th></tr></thead>
            <tbody>
              <tr><td>Q4 knee @ SF1K</td><td>542 workers total; uses S3 Standard then S3 One Zone per stage</td></tr>
              <tr><td>Q9 knee @ SF1K</td><td>1506 workers; 44 cold starts modeled; 10 stages (5 joins)</td></tr>
              <tr><td>Complex queries cost vs Athena</td><td>Odyssey can cost more (Q3,Q5,Q9) - more S3 shuffle; Athena charges scan-only</td></tr>
            </tbody>
          </table>
        </section>'''

def section_comparisons():
    return f'''
        <section id="comparisons">
          <h2>vs Athena and Ditto</h2>
          {eli5("Odyssey is like a transparent meal kit with price/time options. Athena is takeout with one mystery bill. Ditto is a personal chef who must study your taste for every new dish before cooking.")}
          <table class="docs-table">
            <thead><tr><th></th><th>Odyssey</th><th>{ATHENA}</th><th>{DITTO}</th></tr></thead>
            <tbody>
              <tr><td>Planning</td><td>Auto {PARETO} search</td><td>Opaque</td><td>Needs profiling per query</td></tr>
              <tr><td>Cost model</td><td>{AGNOSTIC}</td><td>Scan-based pricing</td><td>Profile-guided</td></tr>
              <tr><td>Worker sizing</td><td>Per-{STAGE} automatic</td><td>N/A (managed)</td><td>User supplies total W</td></tr>
              <tr><td>10 TB scale</td><td>Works (Q14 7x faster)</td><td>Failed Q4 @ SF10K</td><td>Different cloud substrate</td></tr>
            </tbody>
          </table>
          {svg_comparison_matrix()}
          {exbox("When Athena looks cheaper on complex queries", f"<p>Athena bills mostly for <strong>input scan size</strong>, not intermediate S3 traffic between {STAGE}s.</p><p>Odyssey on Q9 moves lots of data through S3 between joins => higher <strong>request + storage</strong> cost even if faster.</p><p>Trade-off: Odyssey gives <strong>control + predictability</strong>; Athena gives simplicity.</p>")}
        </section>'''

def section_glossary():
    return f'''
        <section id="glossary">
          <h2>Glossary (hover terms throughout)</h2>
          {eli5("This page is a dictionary. Every hard word in the lesson is also a dashed blue link you can hover for a kid-friendly explanation and a real example.")}
          <dl class="glossary">
            <dt>{WORKER}</dt><dd>One parallel slice of a {STAGE}; in Odyssey usually one {LAMBDA} invocation on one {PARTITION}. Planner searches worker counts per stage.</dd>
            <dt>{LAMBDA}</dt><dd>AWS FaaS container running operator code. Stateless, billed by GB-seconds. One Lambda ~= one worker in this paper.</dd>
            <dt>{THREAD}</dt><dd>In-process parallelism inside one {WORKER}. Shares memory with sibling threads on the same {CORE}s. Distinct from worker count.</dd>
            <dt>{CORE}</dt><dd>CPU capacity tied to Lambda memory (~1770 MB/core). Heuristics H3-H4 pick integral cores and align partitions.</dd>
            <dt>{DATAFUSION}</dt><dd>Rust SQL engine over Arrow; SessionContext + TableProvider + object_store. See DataFusion prep section.</dd>
            <dt>{PARQUET}</dt><dd>On-disk columnar format with row groups and footer metadata; Odyssey TPC-H tables use GZIP Parquet on S3.</dd>
            <dt>{ARROW}</dt><dd>In-memory columnar batches; decode target after reading Parquet.</dd>
            <dt>{OBJECT_STORE}</dt><dd>S3/GCS abstraction for byte-range reads; register with DataFusion via register_object_store.</dd>
            <dt>{TABLE_PROVIDER}</dt><dd>DataFusion table interface; ListingTable wraps Parquet directories.</dd>
            <dt>{SESSION_CTX}</dt><dd>DataFusion entry point: catalog, object stores, register_parquet, ctx.sql().</dd>
            <dt>{LOGICAL_PLAN}</dt><dd>Relational operator tree before physical execution.</dd>
            <dt>{EXEC_PLAN}</dt><dd>Physical operator tree: ParquetExec, FilterExec, HashJoinExec, etc.</dd>
            <dt>{RECORD_BATCH}</dt><dd>Arrow batch of column arrays; unit operators stream.</dd>
            <dt>{ROW_GROUP}</dt><dd>Horizontal partition inside a Parquet file.</dd>
            <dt>{PUSHDOWN}</dt><dd>Optimizer moves filters into scan to read fewer bytes.</dd>
            <dt>{PARETO}</dt><dd>See hover tip. Multiple plans on the frontier; none dominates another on both axes.</dd>
            <dt>{KNEE}</dt><dd>Balanced plan on that curve - Odyssey can auto-select it.</dd>
            <dt>{STAGE}</dt><dd>Scan, join, or aggregation step with its own Lambda fleet settings.</dd>
            <dt>{IPE}</dt><dd>Stage-by-stage Pareto search with H1-H5 pruning.</dd>
            <dt>{COLD}</dt><dd>Probabilistically modeled in cost model (Section 7.7).</dd>
            <dt>{THROTTLE}</dt><dd>Modeled with exponential latency above ~5500 req/s (a=0.65, b=0.66).</dd>
            <dt>{CARD}</dt><dd>Drives H1 worker bounds and operator time estimates.</dd>
            <dt>H5 {PARTITION} alignment</dt><dd>p_i = w_(i+1); prevents stragglers from uneven splits.</dd>
          </dl>
        </section>'''

def section_summary():
    return f'''
        <section id="summary">
          <h2>Summary</h2>
          {eli5("Serverless SQL is a giant maze of choices. Odyssey is a fast maze solver that tells you the best speed-vs-money routes, checks the map using a smart guesser, then runs the route efficiently.")}
          <ul>
            <li>Wrong {PLAN} on Lambda can cost <strong>50-1000x</strong> vs right plan</li>
            <li>Odyssey = planner + {AGNOSTIC} cost model + hybrid engine</li>
            <li>Incremental Pareto search: ~<strong>1000</strong> configs not <strong>billions</strong></li>
            <li>Must model {COLD} + {THROTTLE} for accurate {KNEE} selection</li>
            <li>Often beats {ATHENA} at large scale; transparent {PARETO} curve for users</li>
          </ul>
          <div class="check-box">
            <h4>Check your understanding (with hints)</h4>
            <ol>
              <li>Why can't VM planners plug into Lambda directly? <em>Hint: stateless workers, S3 shuffle, per-stage elasticity.</em></li>
              <li>Why is worker count {NEIGHBOR} but size {STAGE_CONF}? <em>Hint: output volume vs processing speed.</em></li>
              <li>Why might {ATHENA} cost less on Q9 but hide trade-offs? <em>Hint: scan-based pricing.</em></li>
              <li>What does hybrid execution hide? <em>Hint: {JIT} compile time during interpreted scan.</em></li>
            </ol>
          </div>
          <nav class="page-nav">
            <a href="#start" class="page-nav-link"><div class="page-nav-label">Back to top</div><div class="page-nav-title">Start Here</div></a>
            <a href="#glossary" class="page-nav-link" style="text-align:right;margin-left:auto"><div class="page-nav-label">Reference</div><div class="page-nav-title">Glossary</div></a>
          </nav>
        </section>'''

def all_sections():
    from odyssey_datafusion_section import section_datafusion_prep
    return (
        section_start()
        + section_foundations()
        + section_datafusion_prep()
        + section_landscape()
        + section_problem()
        + section_architecture()
        + section_planner()
        + section_cost_model()
        + section_execution()
        + section_pipeline()
        + section_evaluation()
        + section_comparisons()
        + section_glossary()
        + section_summary()
    )
