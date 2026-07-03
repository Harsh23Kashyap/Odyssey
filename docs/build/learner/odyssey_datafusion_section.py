"""Self-contained DataFusion prep section — full curriculum for meeting prep."""

from odyssey_diagrams import (
    svg_datafusion_arch, svg_parquet_arrow, svg_s3_query_flow,
    svg_object_store_ops, svg_parquet_footer_detail, svg_sql_query_timeline,
    svg_datafusion_odyssey_stack,
)


def section_datafusion_prep():
    # Import terms/helpers after odyssey_learner_parts is fully loaded (lazy from all_sections)
    from odyssey_learner_parts import (
        t, eli5, exbox, recap, plain, answerbox,
        DATAFUSION, PARQUET, ARROW, OBJECT_STORE, TABLE_PROVIDER,
        SESSION_CTX, LOGICAL_PLAN, EXEC_PLAN, LISTING_TABLE, RECORD_BATCH,
        ROW_GROUP, PUSHDOWN, LIST_OP,
        WORKER, LAMBDA, STAGE, PLAN, THROTTLE, PARTITION,
        PARETO, STOCK, JIT, IPE,
    )

    CATALOG = t("Catalog", "Top-level namespace for databases/schemas/tables in DataFusion (default: datafusion.public).", "SELECT * FROM datafusion.public.my_table — or just my_table after registration.")
    SCHEMA = t("Schema", "Collection of tables inside a catalog (like a database in PostgreSQL).", "Default schema is public; you can register custom catalogs for multi-tenant apps.")
    RUNTIME_ENV = t("RuntimeEnv", "DataFusion execution environment: object store registry, memory pool, disk spill, cache manager.", "Where register_object_store actually stores the S3 client.")
    CACHE_MGR = t("CacheManager", "DataFusion component that caches object store LIST results and Parquet file metadata.", "Avoids re-LISTing thousands of S3 keys on every query — Odyssey worries about the same metadata reads at scale.")
    PROJECTION = t("Projection pushdown", "Read only the columns referenced in SELECT, skip unused columns in Parquet.", "SELECT two columns from 100-column table — reader never fetches the other 98 column chunks.")
    LISTING = t("ListingTable", "Same as Listing Table — discovers files under a directory/prefix and treats them as one table.", "All part-00001.parquet, part-00002.parquet under one prefix = one logical table.")

    return f'''
        <section id="datafusion-prep">
          <h2>Apache DataFusion — zero-prerequisite guide</h2>
          <div class="callout warning">
            <div class="callout-icon"><svg viewBox="0 0 24 24" fill="none" stroke="#D97706" stroke-width="2"><path d="M12 9v4M12 17h.01M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/></svg></div>
            <div><strong>Professor Grot's exact message:</strong><br><em>"Meanwhile, I would suggest going through apache datafusion docs to understand the architecture. Following is a quick set of pointers if you want to play around:</em><ul><li><em>File push/pull mechanism (from object store) for apache datafusion.</em></li><li><em>Parquet &amp; apache arrow file structure.</em></li><li><em>As an exercise, try executing an sql query using datafusion on a parquet file stored on s3."</em></li></ul><strong>This section replaces those docs.</strong> See <a href="#df-checklist">Section E</a> for a 1:1 map from each bullet to the answer on this page.</div>
          </div>
          <p>Professor Grot asked you to understand <strong>Apache DataFusion architecture</strong>, object-store push/pull, {PARQUET} + {ARROW} structure, and SQL on Parquet in S3. Content is aligned with the official <a href="https://datafusion.apache.org/python/user-guide/data-sources.html" target="_blank" rel="noopener">DataFusion data sources guide</a> and <a href="https://datafusion.apache.org/ballista/user-guide/python/cloud-storage.html" target="_blank" rel="noopener">S3 querying guide</a> — rewritten here so you never have to open them.</p>
          {eli5(f"Imagine a library robot. <strong>S3</strong> is the warehouse where books ({PARQUET} files) live. <strong>DataFusion</strong> is the robot: it looks up the table of contents (footer), grabs only the chapters it needs (row groups + columns), lays pages on a desk ({ARROW} in memory), and answers your question (SQL). <strong>Odyssey</strong> is the manager who decides how many robots to send and how big each robot is ({WORKER}s / {LAMBDA}s). This page teaches you the robot. The rest of the learner teaches you the manager.")}

          <div class="hero-grid">
            <div class="stat-card"><div class="num">19</div><div class="label">Sections</div></div>
            <div class="stat-card"><div class="num">7</div><div class="label">Diagrams</div></div>
            <div class="stat-card"><div class="num">90</div><div class="label">Min read (slow)</div></div>
            <div class="stat-card"><div class="num">0</div><div class="label">External docs needed</div></div>
          </div>

          <div class="callout info">
            <div class="callout-icon"><svg viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg></div>
            <div><strong>How to use this page:</strong> <a href="#df-checklist">Section E</a> maps Professor Grot's three bullets. Sections A–D build vocabulary. Sections 0–8 teach architecture + object store + Parquet/Arrow + exercises. Sections 9–14: Odyssey bridge, misconceptions, homework answers, meeting script, quiz with answers.</div>
          </div>

          <h3 id="df-zero">A. Start here — what you need before DataFusion</h3>
          <p>You only need four ideas. If these make sense, the rest of the page will click.</p>
          <table class="docs-table">
            <thead><tr><th>Idea</th><th>One sentence</th><th>Why it matters here</th></tr></thead>
            <tbody>
              <tr><td><strong>SQL</strong></td><td>A language to ask questions about tables: <code>SELECT columns FROM table WHERE condition</code></td><td>DataFusion runs SQL for you — you type the question, it figures out how to read files</td></tr>
              <tr><td><strong>S3</strong></td><td>Amazon's storage service: files live in a <em>bucket</em> at paths like <code>s3://my-bucket/folder/file.parquet</code></td><td>Odyssey and DataFusion both read TPC-H data from S3 — no local copy on your laptop</td></tr>
              <tr><td><strong>Parquet file</strong></td><td>A single file on disk/S3 that stores a table in <em>columnar</em> form (all values of column A together, then column B, etc.)</td><td>Efficient for analytics: reading 2 columns from a 100-column table is cheap</td></tr>
              <tr><td><strong>Query engine</strong></td><td>Software that takes SQL + file locations and returns answers</td><td>DataFusion is that engine. Odyssey wraps a similar engine in serverless Lambdas</td></tr>
            </tbody>
          </table>
          {plain("SQL refresher (30 seconds)", "<p>If your query is <code>SELECT name, score FROM demo WHERE score &gt; 50</code>, you are saying: <strong>show me</strong> the <code>name</code> and <code>score</code> columns <strong>from</strong> table <code>demo</code> <strong>only for rows</strong> where <code>score</code> is greater than 50. DataFusion does not store the table itself — it reads a Parquet file you registered as <code>demo</code>.</p>")}

          <h3 id="df-vocab">B. Vocabulary wall (bookmark this)</h3>
          <p>Every bold term below is also a <span class="term-demo">hoverable blue link</span> elsewhere on the page. Read this table once; come back when you forget a word.</p>
          <table class="docs-table">
            <thead><tr><th>Term</th><th>Plain English</th><th>Remember as</th></tr></thead>
            <tbody>
              <tr><td>{SESSION_CTX}</td><td>Your "session" with DataFusion — register tables and run SQL here</td><td>The front desk</td></tr>
              <tr><td>{TABLE_PROVIDER}</td><td>Code that connects a table <em>name</em> to real files</td><td>The librarian who knows where books live</td></tr>
              <tr><td>{LISTING_TABLE}</td><td>A TableProvider that finds all <code>.parquet</code> files under a folder path</td><td>"Everything in this S3 folder is one table"</td></tr>
              <tr><td>{OBJECT_STORE}</td><td>API to GET/PUT/LIST bytes from S3 (not a mounted drive)</td><td>HTTP for files</td></tr>
              <tr><td>{LOGICAL_PLAN}</td><td>What to compute (filter, join, count) — not yet how</td><td>Recipe outline</td></tr>
              <tr><td>{EXEC_PLAN}</td><td>Exact operators that will run (ParquetExec, HashJoinExec, …)</td><td>Recipe with oven temperature and timing</td></tr>
              <tr><td>{ROW_GROUP}</td><td>Chunk of rows inside one Parquet file (~100k rows each)</td><td>One chapter of the book</td></tr>
              <tr><td>{PUSHDOWN}</td><td>Apply <code>WHERE</code> while reading, skip useless data</td><td>Don't read chapters you won't need</td></tr>
              <tr><td>{PROJECTION}</td><td>Read only columns in <code>SELECT</code></td><td>Don't fetch columns you won't show</td></tr>
              <tr><td>{RECORD_BATCH}</td><td>Chunk of rows in memory as {ARROW} columns</td><td>A stack of pages on the desk</td></tr>
            </tbody>
          </table>

          <h3 id="df-row-col">C. Row storage vs column storage (the core idea)</h3>
          <p>Traditional databases often store data <strong>row by row</strong> (all columns of row 1, then all columns of row 2). Parquet stores <strong>column by column</strong> (all names, then all scores). That is why analytics on a few columns is fast.</p>
          {exbox("Same 4 rows, two ways of storing", f"<p><strong>Row layout</strong> (like CSV in memory):</p><table class='docs-table'><thead><tr><th>id</th><th>name</th><th>score</th></tr></thead><tbody><tr><td>1</td><td>alice</td><td>88</td></tr><tr><td>2</td><td>bob</td><td>42</td></tr><tr><td>3</td><td>carol</td><td>95</td></tr><tr><td>4</td><td>dave</td><td>71</td></tr></tbody></table><p><strong>Column layout</strong> (Parquet / {ARROW} in memory):</p><ul><li>Column <code>id</code>: [1, 2, 3, 4]</li><li>Column <code>name</code>: [alice, bob, carol, dave]</li><li>Column <code>score</code>: [88, 42, 95, 71]</li></ul><p>Query <code>SELECT name WHERE score &gt; 50</code> only touches <code>name</code> + <code>score</code> columns — not a fourth mystery column you never asked for.</p>")}
          {recap("Section C — takeaway", f"<p>Parquet and {ARROW} are <strong>columnar</strong>. DataFusion wins by reading <strong>less data from S3</strong> when your SQL only needs a few columns and filters early.</p>")}

          <h3 id="df-s3-basics">D. What is S3 in this context?</h3>
          <p><strong>Amazon S3</strong> is object storage: you upload files, each file has a unique key (path). There is no "database server" on S3 — just files. DataFusion talks to S3 with three operations:</p>
          <ul>
            <li><strong>LIST</strong> — "what files exist under <code>s3://bucket/tpch/lineitem/</code>?"</li>
            <li><strong>GET</strong> — "send me bytes 1000–5000 of file X" (ranged read — critical for Parquet)</li>
            <li><strong>PUT</strong> — "save these bytes as a new file" (query output or Odyssey shuffle)</li>
          </ul>
          {plain("Important misconception", f"<p>DataFusion does <strong>not</strong> mount S3 like a USB drive. Every read is an explicit network request. That is why footer-first reads and {PUSHDOWN} matter — fewer GETs = faster + cheaper.</p>")}

          <h3 id="df-checklist">E. Professor's three pointers — where to find each answer</h3>
          <table class="docs-table">
            <thead><tr><th>Professor said</th><th>Read this section</th><th>You'll be able to say</th></tr></thead>
            <tbody>
              <tr><td><strong>Understand DataFusion architecture</strong></td><td><a href="#df-arch">Section 2</a> + <a href="#df-arch-official">2.5 official subsystems</a></td><td>SessionContext → SQL parser → LogicalPlan → ExecutionPlan → TableProvider → object_store</td></tr>
              <tr><td><strong>File push/pull from object store</strong></td><td><a href="#df-object-store">Section 3</a> (GET pull, PUT push, LIST discover)</td><td>register_object_store + ranged GETs; write_parquet / INSERT uses PUT</td></tr>
              <tr><td><strong>Parquet &amp; Arrow file structure</strong></td><td><a href="#df-parquet">Section 4</a> + <a href="#df-arrow">Section 5</a></td><td>Row groups, column chunks, footer stats; Arrow RecordBatches in RAM</td></tr>
              <tr><td><strong>Exercise: SQL on S3 Parquet</strong></td><td><a href="#df-exercise-s3">Section 8</a> + <a href="#df-exercise-complete">8.2 complete script</a></td><td>I ran register_object_store + register_parquet + ctx.sql on s3://…</td></tr>
            </tbody>
          </table>

          <h3 id="df-stack">0. The two-layer picture (DataFusion vs Odyssey)</h3>
          {svg_datafusion_odyssey_stack()}
          {exbox("One sentence for the meeting", f"<p><strong>DataFusion</strong> is the columnar SQL engine layer (how to read {PARQUET} from S3 and execute operators). <strong>Odyssey</strong> is the serverless planning layer above it (how many {LAMBDA}s, how much memory, how to {PARTITION}, {PARETO} cost vs latency). Professor prep = understand the engine layer so Odyssey's choices make sense.</p>")}

          <h3 id="df-what-is">1. What is Apache DataFusion?</h3>
          <p>{DATAFUSION} is an open-source <strong>analytic query engine</strong> written in Rust. Think of it as a <strong>library you embed</strong> in another program — not a database server you install and connect to with JDBC.</p>
          {plain("What does embeddable mean?", f"<p>You do not run <code>datafusion-server start</code>. You write Python or Rust code: create a {SESSION_CTX}, register files, call <code>ctx.sql(...)</code>. The engine runs <strong>inside your process</strong> (one laptop, one container, or one Lambda). Odyssey uses a <em>different</em> planner but similar <em>operators</em> inside each {LAMBDA}.</p>")}
          <table class="docs-table">
            <thead><tr><th>Property</th><th>What it means</th><th>Odyssey connection</th></tr></thead>
            <tbody>
              <tr><td>Built on {ARROW}</td><td>All operators run on columnar batches in memory</td><td>Odyssey scan/join/agg kernels also process columnar data after GZIP {PARQUET} decode</td></tr>
              <tr><td>Reads {PARQUET}</td><td>Native Parquet reader with pushdown</td><td>TPC-H tables in Odyssey eval are GZIP {PARQUET} on S3, &lt;1 GB per file</td></tr>
              <tr><td>SQL + DataFrame API</td><td>ANSI SQL, CTEs, window functions (subset)</td><td>Odyssey accepts SQL; uses {STOCK} planner (HyperDB) for logical plan, not DataFusion planner</td></tr>
              <tr><td>Modular</td><td>Swap planners, formats, object stores via traits</td><td>Odyssey builds its own serverless planner + cost model on similar operator vocabulary</td></tr>
              <tr><td>Single process default</td><td>One machine runs the full plan</td><td>Odyssey runs <em>many</em> {LAMBDA}s + S3 shuffle between {STAGE}s</td></tr>
            </tbody>
          </table>
          {recap("Section 1 — takeaway", f"<p>DataFusion = <strong>SQL engine library</strong> over {ARROW}, reads {PARQUET} from local disk or S3. Odyssey = <strong>distributed planner</strong> that runs many {LAMBDA}s doing the same kind of scan/join/agg work.</p>")}

          <h3 id="df-arch">2. Architecture — every component explained</h3>
          <p>You interact almost entirely through <strong>{SESSION_CTX}</strong>. Everything else hangs off it.</p>
          {svg_datafusion_arch()}

          <h4 id="df-arch-session">2.1 {SESSION_CTX}</h4>
          <p>The "connection" object. One context = one configuration + one catalog state. <strong>You will use this for every exercise.</strong></p>
          {exbox("Lifecycle in plain steps", "<ol><li><code>ctx = SessionContext()</code> — create empty session</li><li><code>ctx.register_object_store('s3://', ...)</code> — teach it how to talk to S3 (only if paths are on S3)</li><li><code>ctx.register_parquet('lineitem', 's3://bucket/...')</code> — give SQL name <code>lineitem</code> to a folder of Parquet files</li><li><code>df = ctx.sql('SELECT ...')</code> — plan + execute query</li><li><code>df.show()</code> — print results; <code>df.explain()</code> — print physical plan</li></ol>")}
          <ul>
            <li><strong>Registers tables:</strong> <code>register_parquet</code>, <code>register_csv</code>, <code>register_table</code></li>
            <li><strong>Registers object stores:</strong> <code>register_object_store("s3://", ...)</code></li>
            <li><strong>Runs SQL:</strong> <code>ctx.sql("SELECT ...")</code> → returns a DataFrame</li>
            <li><strong>Default catalog:</strong> <code>datafusion.public</code> ({CATALOG} → {SCHEMA} → table)</li>
          </ul>

          <h4 id="df-arch-plans">2.2 Plans: logical vs physical</h4>
          <table class="docs-table">
            <thead><tr><th>Stage</th><th>Name</th><th>Contains</th><th>Example</th></tr></thead>
            <tbody>
              <tr><td>Parse</td><td>SQL text</td><td>Raw query string</td><td><code>SELECT a, COUNT(*) FROM t WHERE b &lt; 10 GROUP BY a</code></td></tr>
              <tr><td>Logical</td><td>{LOGICAL_PLAN}</td><td>Relational algebra tree</td><td>Aggregate ← Filter ← Scan(t)</td></tr>
              <tr><td>Optimize</td><td>Rewritten logical plan</td><td>{PUSHDOWN}, {PROJECTION}, limit pushdown</td><td>Filter merged into Scan</td></tr>
              <tr><td>Physical</td><td>{EXEC_PLAN}</td><td>Executable operators</td><td>AggregateExec ← ParquetExec (with pushed predicate)</td></tr>
              <tr><td>Execute</td><td>Streaming {RECORD_BATCH}es</td><td>{ARROW} data flowing up the tree</td><td>Batches of 8192 rows at a time</td></tr>
            </tbody>
          </table>
          {exbox("Key operators you will see in EXPLAIN output", f"<ul><li><strong>ParquetExec</strong> — reads Parquet files (local or S3)</li><li><strong>FilterExec</strong> — applies predicates (sometimes merged into scan)</li><li><strong>ProjectionExec</strong> — selects columns</li><li><strong>HashJoinExec</strong> — equi-join via hash table</li><li><strong>AggregateExec</strong> — GROUP BY / aggregates</li><li><strong>CoalescePartitionsExec</strong> — merges parallel streams</li></ul><p>Odyssey's engine has analogous scan/join/agg operators compiled for {LAMBDA}.</p>")}
          {exbox("Sample explain() output — annotated", f"<p>When you call <code>df.explain()</code>, you might see something like:</p><div class='code-wrapper'><pre><code>AggregateExec: groupBy=[[l_returnflag]], aggr=[[COUNT(*)]]\n  ParquetExec: file_groups={{1 group: [[s3://bucket/lineitem/part-0001.parquet]]}}\n    projection=[l_returnflag, l_shipdate]\n    predicate=l_shipdate &lt;= 1998-09-02</code></pre></div><p><strong>How to read it bottom-up:</strong></p><ul><li><strong>ParquetExec</strong> — reads S3 file(s); <code>projection</code> = only two columns fetched; <code>predicate</code> = filter pushed into scan ({PUSHDOWN})</li><li><strong>AggregateExec</strong> — counts rows grouped by <code>l_returnflag</code> after the scan/filter</li></ul><p>No separate FilterExec line? The optimizer merged the filter into ParquetExec — that is pushdown working.</p>")}

          <h4 id="df-arch-tableprovider">2.3 {TABLE_PROVIDER} and {LISTING_TABLE}</h4>
          <p>A {TABLE_PROVIDER} is the bridge between a <strong>table name</strong> and <strong>bytes on disk/S3</strong>. Required methods:</p>
          <ul>
            <li><code>schema()</code> — column names and types</li>
            <li><code>scan()</code> — returns an {EXEC_PLAN} leaf node (does NOT execute yet — planning only)</li>
            <li><code>supports_filters_pushdown()</code> — tells optimizer which filters can move into the scan</li>
          </ul>
          <p><strong>{LISTING_TABLE}</strong> is the built-in provider for directories of files. When you call <code>register_parquet("t", "s3://bucket/path/")</code>, DataFusion:</p>
          <ol>
            <li>{LIST_OP}s the prefix to find <code>*.parquet</code> files</li>
            <li>Reads footer metadata from each file to learn schema + row group stats</li>
            <li>Registers a logical table <code>t</code> backed by all those files</li>
          </ol>

          <h4 id="df-arch-runtime">2.4 {RUNTIME_ENV} and {CACHE_MGR}</h4>
          <p>Behind {SESSION_CTX} sits the runtime:</p>
          <ul>
            <li><strong>ObjectStoreRegistry</strong> — maps <code>s3://</code> prefix → S3 client implementation</li>
            <li><strong>{CACHE_MGR}</strong> — caches LIST results + per-file metadata (huge win on S3)</li>
            <li><strong>MemoryPool / DiskManager</strong> — spill to disk if RAM exhausted (less relevant on fixed-RAM {LAMBDA})</li>
          </ul>
          {exbox("Odyssey parallel", f"<p>When 1506 {WORKER}s hit S3 (Q9 knee plan), metadata cache and {THROTTLE} matter. Odyssey's cost model explicitly models invoke limits (1000 {LAMBDA}s per 10 sec) and S3 slowdown — same phenomena DataFusion's {CACHE_MGR} tries to mitigate in a single process.</p>")}
          <h4 id="df-arch-official">2.5 Official architecture subsystems (from DataFusion docs / SIGMOD paper)</h4>
          <p>The official DataFusion architecture has modular subsystems. You do not implement these — but naming them in the meeting shows you read the architecture docs.</p>
          <table class="docs-table">
            <thead><tr><th>Subsystem</th><th>What it does</th><th>You touch it via</th></tr></thead>
            <tbody>
              <tr><td><strong>SQL parser</strong> (sqlparser-rs)</td><td>Turns SQL text into an initial plan</td><td><code>ctx.sql("SELECT ...")</code></td></tr>
              <tr><td><strong>Logical planner + optimizer</strong></td><td>Builds {LOGICAL_PLAN}, applies {PUSHDOWN}, {PROJECTION}, limit pushdown</td><td>Automatic before execution</td></tr>
              <tr><td><strong>Physical planner</strong></td><td>Picks concrete algorithms → {EXEC_PLAN} (HashJoin vs SortMerge, etc.)</td><td>Visible in <code>explain()</code></td></tr>
              <tr><td><strong>Execution engine</strong></td><td>Runs operators, streams {RECORD_BATCH}es</td><td><code>df.show()</code>, <code>df.collect()</code></td></tr>
              <tr><td><strong>Data sources / {TABLE_PROVIDER}</strong></td><td>Parquet, CSV, JSON, Avro, Arrow IPC — same API for built-in and custom sources</td><td><code>register_parquet</code>, <code>register_csv</code></td></tr>
              <tr><td><strong>{RUNTIME_ENV}</strong></td><td>Object store registry, memory pool, disk spill, {CACHE_MGR}</td><td><code>register_object_store</code></td></tr>
            </tbody>
          </table>
          {plain("From the official docs", f"<p><strong>SessionContext</strong> is the main interface: create DataFrames, register tables, run SQL. All queries on the same context share config and resources (memory limits, registered stores). See <a href='https://docs.rs/datafusion/latest/datafusion/execution/context/struct.SessionContext.html' target='_blank' rel='noopener'>SessionContext docs</a>.</p>")}
          {recap("Section 2 — takeaway", f"<p>Everything flows through {SESSION_CTX}. SQL becomes a {LOGICAL_PLAN}, gets optimized, becomes an {EXEC_PLAN} of operators, streams {RECORD_BATCH}es of {ARROW} data. Files are reached via {TABLE_PROVIDER} + {OBJECT_STORE}.</p>")}

          <h3 id="df-object-store">3. Object store — push, pull, and list (Professor pointer #1)</h3>
          <p>DataFusion does <strong>not</strong> mount S3 as a filesystem. Every byte goes through the Rust <code>object_store</code> crate — a trait implemented for S3, GCS, Azure, local disk.</p>
          {eli5("Pull (GET) is asking the warehouse to send you specific pages. Push (PUT) is sending a new package back. List (LIST) is asking 'what packages exist in aisle 7?' Professor Grot's homework item #1 is exactly this mechanism.")}
          {svg_object_store_ops()}

          <h4 id="df-os-register">3.1 Registration (the wiring step)</h4>
          <div class="code-wrapper">
            <pre><code>from datafusion.object_store import AmazonS3

s3 = AmazonS3(
    bucket_name="my-bucket",
    region="us-west-2",
    access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),      # optional if env set
    secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
)
# Scheme MUST be "s3://" (with slashes) — not "s3"
ctx.register_object_store("s3://", s3, None)</code></pre>
          </div>
          <p>After this, any path starting with <code>s3://</code> routes through your S3 client. Credentials can also come from environment variables, <code>~/.aws/credentials</code>, or IAM role.</p>
          {exbox("Line-by-line: what register_object_store does", "<ol><li><code>AmazonS3(...)</code> — builds a client with bucket + region + credentials</li><li><code>register_object_store('s3://', s3, None)</code> — tells DataFusion: whenever you see a path starting with <code>s3://</code>, use <em>this</em> client to GET/PUT/LIST</li><li>Without this step, <code>register_parquet('t', 's3://...')</code> fails — the engine does not know how to reach S3</li></ol><p>The string must be <code>s3://</code> with slashes. <code>s3</code> alone will not match paths.</p>")}
          {plain("Official docs: correct vs wrong registration", "<p>Per <a href='https://datafusion.apache.org/ballista/user-guide/python/cloud-storage.html' target='_blank' rel='noopener'>DataFusion S3 guide</a>:</p><ul><li>❌ <code>register_object_store('s3', store)</code> — produces invalid URL <code>s3my-bucket</code></li><li>❌ <code>register_object_store('s3://my-bucket', store)</code> — bucket-specific prefix; DataFusion expects generic <code>s3://</code></li><li>✅ <code>register_object_store('s3://', store)</code> — resolves <em>any</em> <code>s3://bucket/path/file.parquet</code></li></ul>")}
          {exbox("Credentials without hard-coded keys (EC2 / ECS / Lambda)", "<p>Official pattern: omit <code>access_key_id</code> and <code>secret_access_key</code>. <code>AmazonS3</code> uses the AWS default credential chain — environment variables, <code>~/.aws/credentials</code>, or IAM instance/task role.</p><div class='code-wrapper'><pre><code>s3 = AmazonS3(bucket_name=\"my-bucket\", region=\"us-west-2\")\nctx.register_object_store(\"s3://\", s3, None)</code></pre></div><p>Also reads <code>AWS_REGION</code>, <code>AWS_ACCESS_KEY_ID</code>, <code>AWS_SECRET_ACCESS_KEY</code> from environment if set.</p>")}

          <h4 id="df-os-pull">3.2 Pull (GET) — how reads actually work</h4>
          <p>Parquet reading on S3 is a sequence of <strong>ranged GET requests</strong>, not "download whole file":</p>
          <ol>
            <li><strong>GET last 8 bytes</strong> — read footer length</li>
            <li><strong>GET footer metadata</strong> — Thrift-encoded schema, row group locations, column statistics (min/max)</li>
            <li><strong>Planner decides</strong> which row groups and columns are needed ({PUSHDOWN} + {PROJECTION})</li>
            <li><strong>GET only those byte ranges</strong> — column chunks for relevant row groups</li>
            <li><strong>Decompress + decode</strong> — GZIP → {ARROW} arrays (CPU work — Odyssey "process" term in cost model)</li>
          </ol>
          {exbox("Concrete byte-range example", "<p>File size 500 MB. Query: <code>SELECT shipdate WHERE quantity &gt; 100</code>.</p><ul><li>GET bytes [499999992, 500000000] — footer length (8 bytes)</li><li>GET bytes [499000000, 499999992] — footer metadata (~1 MB)</li><li>Stats say row groups 3,7,9 have quantity max &gt; 100 → skip other 7 row groups</li><li>GET only <code>shipdate</code> + <code>quantity</code> column chunks for groups 3,7,9 — maybe 40 MB not 500 MB</li></ul>")}

          <h4 id="df-os-push">3.3 Push (PUT) — writes</h4>
          <p><strong>Push</strong> is the opposite of pull: upload bytes to object storage. Official APIs include <code>write_parquet</code>, <code>INSERT INTO</code>, and COPY-style sinks. Each new file = one or more PUT requests.</p>
          <div class="code-wrapper">
            <pre><code># Push query results back to S3 (after register_object_store)
# ExecutionPlan from a query can be written as partitioned Parquet:
await ctx.write_parquet(plan, "s3://my-bucket/output/", writer_properties=None)

# Or SQL DML (in-memory default implementation in SessionContext):
ctx.sql("INSERT INTO output_table SELECT * FROM lineitem WHERE ...")</code></pre>
          </div>
          <p>Odyssey's serverless shuffle <strong>always</strong> uses PUT: each {STAGE} writes {PARTITION} files to S3 for the next {STAGE} to GET. DataFusion push is the same S3 mechanism at smaller scale.</p>
          {exbox("Pull vs push in one sentence each", "<ul><li><strong>Pull (GET):</strong> DataFusion asks S3 for byte ranges when <em>reading</em> Parquet (footer, then column chunks).</li><li><strong>Push (PUT):</strong> DataFusion sends bytes to S3 when <em>writing</em> query output or intermediate results.</li><li><strong>List (LIST):</strong> DataFusion asks S3 what files exist under a prefix before it can read them.</li></ul>")}

          <h4 id="df-os-list">3.4 {LIST_OP} — discovery</h4>
          <p>Before reading, {LISTING_TABLE} must discover files. <code>LIST s3://bucket/tpch/lineitem/</code> returns keys like <code>part-00001.parquet</code>. On buckets with millions of keys this is slow — {CACHE_MGR} caches the listing.</p>
          {svg_s3_query_flow()}
          {recap("Section 3 — takeaway", f"<p><strong>LIST</strong> finds files. <strong>GET</strong> pulls byte ranges (footer first, then column chunks). <strong>PUT</strong> writes results. Odyssey's shuffle between {STAGE}s is mostly PUT + GET at massive parallelism — hence {THROTTLE} in the cost model.</p>")}

          <h3 id="df-parquet">4. Apache Parquet — on-disk structure (Professor pointer #2, part 1)</h3>
          <p>Professor Grot's second pointer (Parquet structure). A <code>.parquet</code> file is one binary blob. You cannot open it in a text editor and read rows. DataFusion reads <strong>metadata first</strong> (footer at the end of the file), then pulls only the column chunks it needs.</p>
          {svg_parquet_footer_detail()}
          <div class="diagram-grid">
            {svg_parquet_arrow()}
          </div>

          <h4 id="df-parquet-hierarchy">4.1 Hierarchy inside one file</h4>
          <table class="docs-table">
            <thead><tr><th>Level</th><th>What it is</th><th>Analogy</th></tr></thead>
            <tbody>
              <tr><td><strong>File</strong></td><td>One .parquet object in S3</td><td>One binder in a filing cabinet</td></tr>
              <tr><td><strong>{ROW_GROUP}</strong></td><td>Horizontal slice of rows (e.g. 100k rows)</td><td>One chapter in the binder</td></tr>
              <tr><td><strong>Column chunk</strong></td><td>All values for one column in that row group</td><td>One typed column stored together (columnar!)</td></tr>
              <tr><td><strong>Page</strong></td><td>Sub-chunk inside column chunk (dictionary page + data pages)</td><td>Pages in the chapter</td></tr>
              <tr><td><strong>Footer</strong></td><td>Thrift metadata at end of file</td><td>Table of contents + statistics</td></tr>
            </tbody>
          </table>

          <h4 id="df-parquet-encodings">4.2 Column encodings inside Parquet (what decode means)</h4>
          <p>Inside each column chunk, values are encoded — not stored as plain text. DataFusion's Parquet reader (native Arrow Rust implementation) decodes these into {ARROW}:</p>
          <table class="docs-table">
            <thead><tr><th>Encoding</th><th>What it stores</th><th>Good for</th></tr></thead>
            <tbody>
              <tr><td><strong>Dictionary</strong></td><td>Small set of unique values + indices per row</td><td>Repeated strings (country codes, status flags)</td></tr>
              <tr><td><strong>RLE / bit-packing</strong></td><td>Run-length encoded integers</td><td>Sorted or repetitive numeric columns</td></tr>
              <tr><td><strong>Plain</strong></td><td>Raw values</td><td>High-cardinality floats</td></tr>
            </tbody>
          </table>
          <p>Official DataFusion Parquet reader also supports <strong>late materialization</strong> (read indices first, materialize values only for rows that pass filters), <strong>bloom filters</strong>, and <strong>nested types</strong> — same features cited in the SIGMOD DataFusion paper.</p>

          <h4 id="df-parquet-stats">4.3 Statistics and pruning (why columnar matters)</h4>
          <p>Each column chunk stores <strong>min/max statistics</strong> in metadata. The optimizer uses them for {PUSHDOWN}:</p>
          <ul>
            <li>If <code>WHERE l_shipdate &lt;= '1998-09-02'</code> and row group min date is <code>1998-10-01</code> → skip entire row group (zero bytes read)</li>
            <li><strong>Bloom filters</strong> (optional in Parquet) — faster membership tests for equality predicates</li>
            <li><strong>Page index</strong> — skip individual pages within a chunk</li>
          </ul>
          {exbox("Odyssey eval dataset facts (from paper)", f"<ul><li>TPC-H tables stored as <strong>GZIP-compressed {PARQUET}</strong> on S3</li><li>Each file <strong>&lt; 1 GB</strong> (fits Lambda memory constraints)</li><li>Scan operator reads metadata first to fetch only necessary columns ({PUSHDOWN} + {PROJECTION} same idea)</li><li>Decompress GZIP is real CPU — shows up in Odyssey process time</li></ul>")}
          {exbox("Walk through one file with a magnifying glass", f"<p>Suppose <code>lineitem_part-00001.parquet</code> is 600 MB on S3.</p><ol><li>Footer says: 6 {ROW_GROUP}s, columns include <code>l_shipdate</code>, <code>l_returnflag</code>, <code>l_quantity</code>, …</li><li>Each row group has stats: <code>l_shipdate</code> min/max, <code>l_quantity</code> min/max</li><li>Your SQL filters <code>l_shipdate &lt;= 1998-09-02</code> — row groups 4 and 5 have min date 1998-10-01 → <strong>skip them entirely</strong></li><li>You only SELECT <code>l_returnflag</code> — never read <code>l_quantity</code> column chunks at all</li><li>Result: maybe 50 MB read from S3 instead of 600 MB</li></ol>")}
          {recap("Section 4 — takeaway", f"<p>Parquet = columnar <strong>on disk</strong>. Footer = table of contents + statistics. {PUSHDOWN} and {PROJECTION} use that metadata to skip row groups and columns.</p>")}

          <h3 id="df-arrow">5. Apache Arrow — in-memory structure (Professor pointer #2, part 2)</h3>
          <p>{ARROW} is the <strong>in-memory</strong> columnar format. {PARQUET} is for storage; {ARROW} is for computation. DataFusion is built on Arrow end-to-end — every operator consumes and produces Arrow data.</p>
          <table class="docs-table">
            <thead><tr><th>Concept</th><th>Meaning</th></tr></thead>
            <tbody>
              <tr><td><strong>Column array</strong></td><td>Contiguous buffer for one column (e.g. 8192 int64 values in a row)</td></tr>
              <tr><td><strong>{RECORD_BATCH}</strong></td><td>Collection of column arrays with the <em>same row count</em> — the unit operators process</td></tr>
              <tr><td><strong>Schema</strong></td><td>Names + types of all columns</td></tr>
              <tr><td><strong>Zero-copy</strong></td><td>Arrow memory can be shared between processes/libraries without serializing (Rust/Python via PyArrow)</td></tr>
            </tbody>
          </table>
          {eli5("Parquet is a <strong>packed suitcase</strong> in the S3 warehouse. Arrow is the <strong>clothes laid out on the bed</strong> so you can sort/filter them quickly. DataFusion unpacks the suitcase (decode) then works on the bed (operators).")}

          <h4 id="df-arrow-decode">5.1 The decode step (hidden cost)</h4>
          <p>Pipeline inside one read:</p>
          <ol>
            <li>S3 GET compressed bytes (GZIP)</li>
            <li>Decompress to raw column bytes</li>
            <li>Decode Parquet encoding (dictionary, RLE, plain) → {ARROW} arrays</li>
            <li>Run FilterExec / JoinExec / AggregateExec on {ARROW}</li>
          </ol>
          <p>Step 2–3 is why "scan" is not free even if S3 is fast. Odyssey's cost model separates <strong>fetch</strong> (S3) from <strong>process</strong> (decode + compute).</p>
          {exbox("RecordBatch as a real mini-table", f"<p>After decoding one batch (say 3 rows) into {ARROW}:</p><ul><li><code>l_returnflag</code>: [N, N, R]</li><li><code>l_shipdate</code>: [1998-08-01, 1998-07-15, 1998-09-01]</li></ul><p>Filter <code>shipdate &lt;= 1998-09-02</code> keeps all three rows. <code>AggregateExec</code> then counts N's and R's. Operators never see 'rows' as objects — they see <strong>column arrays</strong>.</p>")}
          {recap("Section 5 — takeaway", f"<p>{PARQUET} = storage format (compressed, on S3). {ARROW} = compute format (column arrays in RAM). DataFusion converts Parquet → Arrow, then runs operators on {RECORD_BATCH}es.</p>")}

          <h3 id="df-walkthrough">6. Full walkthrough — one SQL query step by step</h3>
          {svg_sql_query_timeline()}
          <p>Query: <code>SELECT l_returnflag, COUNT(*) FROM lineitem WHERE l_shipdate &lt;= '1998-09-02' GROUP BY l_returnflag</code> on <code>s3://bucket/tpch/lineitem/</code></p>
          <div class="step"><div class="step-number">1</div><div class="step-content"><div class="step-title">You call ctx.sql(...)</div><p><strong>You type:</strong> the SQL string. <strong>Engine does:</strong> hands it to the parser inside {SESSION_CTX}. <strong>You see:</strong> nothing yet — planning has started.</p></div></div>
          <div class="step"><div class="step-number">2</div><div class="step-content"><div class="step-title">Parse → {LOGICAL_PLAN}</div><p><strong>Engine builds tree:</strong> <code>Aggregate(GROUP BY returnflag, COUNT(*)) ← Filter(shipdate &lt;= ...) ← Scan(lineitem)</code>. <strong>Meaning:</strong> read table → throw away bad dates → count by flag. Still no S3 calls.</p></div></div>
          <div class="step"><div class="step-number">3</div><div class="step-content"><div class="step-title">Optimize</div><p><strong>Engine rewrites:</strong> merge Filter into Scan; keep only <code>l_returnflag</code> + <code>l_shipdate</code> columns ({PROJECTION} + {PUSHDOWN}). <strong>Why you care:</strong> fewer S3 bytes later.</p></div></div>
          <div class="step"><div class="step-number">4</div><div class="step-content"><div class="step-title">Physical plan</div><p><strong>Engine picks operators:</strong> <code>AggregateExec ← ParquetExec(...)</code>. <strong>You can inspect:</strong> <code>df.explain()</code> shows this tree before execution.</p></div></div>
          <div class="step"><div class="step-number">5</div><div class="step-content"><div class="step-title">{LIST_OP} + metadata</div><p><strong>Engine calls S3:</strong> LIST prefix → find <code>part-*.parquet</code>; GET footer bytes per file. <strong>Still cheap</strong> compared to reading whole files.</p></div></div>
          <div class="step"><div class="step-number">6</div><div class="step-content"><div class="step-title">Parallel scan</div><p><strong>Engine calls S3:</strong> ranged GETs for needed column chunks per {ROW_GROUP}. <strong>CPU work:</strong> GZIP decompress + decode to {RECORD_BATCH}es. <strong>Odyssey difference:</strong> many {LAMBDA}s do this in parallel instead of one thread pool.</p></div></div>
          <div class="step"><div class="step-number">7</div><div class="step-content"><div class="step-title">Execute operators</div><p><strong>Engine runs:</strong> filter (if not fully pushed), hash aggregate, stream results. <strong>You see:</strong> <code>df.show()</code> prints a small result table — e.g. two rows for return flags N and R with counts.</p></div></div>
          {exbox("What Odyssey adds on top of step 6", f"<p>Instead of one process with a thread pool, Odyssey might spawn <strong>200 {LAMBDA}s</strong> each reading one {PARTITION} file (one row group's worth of data). The <strong>planner</strong> decides 200 vs 20 vs 2000 — that's the {PLAN} search space. DataFusion teaches you what each reader <em>does inside</em>; Odyssey teaches you <em>how many readers</em> and <em>how big</em>.</p>")}

          <h3 id="df-exercise-local">7. Exercise A — local Parquet (no AWS needed)</h3>
          <p><strong>Do this first.</strong> Same concepts as S3, but the file is on your disk — no credentials, no network. If Exercise A works, Exercise B is just adding <code>register_object_store</code>.</p>
          <div class="code-wrapper">
            <pre><code>pip install datafusion pyarrow pandas

import pyarrow as pa
import pyarrow.parquet as pq
from datafusion import SessionContext

# Create tiny table
table = pa.table({{
    "id": [1, 2, 3, 4, 5],
    "name": ["alice", "bob", "carol", "dave", "eve"],
    "score": [88, 42, 95, 71, 42],
}})
pq.write_table(table, "demo.parquet")

ctx = SessionContext()
ctx.register_parquet("demo", "demo.parquet")

# SQL
ctx.sql("SELECT name, score FROM demo WHERE score &gt; 50 ORDER BY score DESC").show()

# See the physical plan (look for ParquetExec + Filter)
ctx.sql("SELECT name FROM demo WHERE score &gt; 50").explain()</code></pre>
          </div>
          {exbox("Line-by-line commentary", f"<ul><li><code>pa.table(...)</code> — build tiny in-memory table (5 rows)</li><li><code>pq.write_table(..., 'demo.parquet')</code> — save as Parquet on disk (you just created a Parquet file!)</li><li><code>SessionContext()</code> — start DataFusion session</li><li><code>register_parquet('demo', 'demo.parquet')</code> — SQL name <code>demo</code> maps to that file</li><li><code>ctx.sql(...)</code> — plan + run; <code>WHERE score &gt; 50</code> triggers {PUSHDOWN}</li><li><code>.show()</code> — prints: carol 95, dave 71, bob 88 (ordered DESC)</li><li><code>.explain()</code> — proves ParquetExec read local file with filter</li></ul>")}
          {exbox("What to verify", "<ol><li>Output shows bob, carol, dave sorted by score</li><li><code>explain()</code> mentions <code>ParquetExec</code> and filter pushdown</li><li>You now understand: register table → SQL → plan → read local file</li></ol>")}

          <h3 id="df-exercise-s3">8. Exercise B — SQL on Parquet in S3 (professor's exact homework)</h3>
          <p>This is homework item #3: <strong>execute SQL using DataFusion on Parquet stored in S3</strong>. Replace <code>YOUR-BUCKET</code> and paths with your bucket. You need AWS credentials in the environment or <code>~/.aws/credentials</code>.</p>
          <div class="code-wrapper">
            <pre><code>pip install datafusion pyarrow

import os
from datafusion import SessionContext
from datafusion.object_store import AmazonS3

ctx = SessionContext()

# Step 1: Wire S3 (pull reads)
s3 = AmazonS3(
    bucket_name="YOUR-BUCKET",
    region="us-west-2",
    access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
    secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
)
ctx.register_object_store("s3://", s3, None)

# Step 2: Register Parquet directory as table
ctx.register_parquet("lineitem", "s3://YOUR-BUCKET/tpch/lineitem/")

# Step 3: SQL
df = ctx.sql("""
    SELECT l_returnflag, l_linestatus, COUNT(*) AS cnt
    FROM lineitem
    WHERE l_shipdate &lt;= DATE '1998-09-02'
    GROUP BY l_returnflag, l_linestatus
""")
df.show()
df.explain()</code></pre>
          </div>
          <p>SQL DDL alternative (DataFusion CLI):</p>
          <div class="code-wrapper">
            <pre><code>CREATE EXTERNAL TABLE lineitem
STORED AS PARQUET
LOCATION 's3://YOUR-BUCKET/tpch/lineitem/';

SELECT COUNT(*) FROM lineitem WHERE l_quantity &gt; 25;</code></pre>
          </div>

          {exbox("Line-by-line commentary (S3 version)", f"<ul><li><strong>Step 1</strong> — <code>register_object_store</code> wires S3 GET/PUT/LIST (homework item #1)</li><li><strong>Step 2</strong> — <code>register_parquet</code> creates {LISTING_TABLE}: LISTs prefix, reads footers, registers table name</li><li><strong>Step 3</strong> — SQL runs scan with {PUSHDOWN} on <code>l_shipdate</code>, aggregate on flags</li><li><code>df.show()</code> — human-readable answer; <code>df.explain()</code> — proof of ParquetExec + predicate</li></ul><p>If you can describe these three steps in the meeting, you have done the professor's exercise.</p>")}

          <h4 id="df-troubleshoot">8.1 Troubleshooting</h4>
          <table class="docs-table">
            <thead><tr><th>Error / symptom</th><th>Cause</th><th>Fix</th></tr></thead>
            <tbody>
              <tr><td><code>No suitable object store found</code></td><td>Missing or wrong <code>register_object_store</code></td><td>Call <code>register_object_store("s3://", ...)</code> <em>before</em> <code>register_parquet</code></td></tr>
              <tr><td>Invalid URL / scheme error</td><td>Registered <code>s3</code> not <code>s3://</code></td><td>Use <code>register_object_store("s3://", ...)</code> — official docs warn <code>s3</code> alone breaks URL building</td></tr>
              <tr><td>Access Denied</td><td>IAM/credentials</td><td>Check env vars; bucket policy; region match; or use IAM role (omit keys)</td></tr>
              <tr><td>Table not found</td><td>Wrong path or empty prefix</td><td>LIST bucket manually; ensure .parquet files exist</td></tr>
              <tr><td>Slow first query</td><td>LIST + metadata cold</td><td>Normal; {CACHE_MGR} speeds up repeat queries</td></tr>
              <tr><td>Schema mismatch</td><td>Files in prefix have different schemas</td><td>Use homogeneous partitions only</td></tr>
            </tbody>
          </table>

          <h4 id="df-exercise-complete">8.2 Complete S3 script (from official DataFusion / Ballista pattern)</h4>
          <p>Copy-paste template matching the <a href="https://datafusion.apache.org/python/user-guide/data-sources.html" target="_blank" rel="noopener">official object store example</a> and <a href="https://datafusion.apache.org/ballista/user-guide/python/cloud-storage.html" target="_blank" rel="noopener">TPC-H on S3 pattern</a>:</p>
          <div class="code-wrapper">
            <pre><code>import os
from datafusion import SessionContext
from datafusion.object_store import AmazonS3

os.environ.setdefault("AWS_REGION", "us-west-2")

ctx = SessionContext()

# REQUIRED: register generic s3:// prefix (official docs)
ctx.register_object_store("s3://", AmazonS3(
    bucket_name="my-data-bucket",
    region="us-west-2",
))

# Option A: register_parquet (Python API)
ctx.register_parquet("lineitem", "s3://my-data-bucket/tpch/lineitem/")

# Option B: CREATE EXTERNAL TABLE (SQL DDL — same as Ballista docs)
ctx.sql("""
    CREATE EXTERNAL TABLE orders
    STORED AS PARQUET
    LOCATION 's3://my-data-bucket/tpch/orders/'
""")

# Professor's exercise: run SQL on S3 Parquet
ctx.sql("SHOW TABLES").show()
ctx.sql("SELECT COUNT(*) AS n FROM lineitem").show()
ctx.sql("""
    SELECT l_returnflag, COUNT(*) AS cnt
    FROM lineitem
    WHERE l_shipdate &lt;= DATE '1998-09-02'
    GROUP BY l_returnflag
""").show()</code></pre>
          </div>
          {exbox("What success looks like", "<ol><li><code>SHOW TABLES</code> lists <code>lineitem</code>, <code>orders</code></li><li><code>COUNT(*)</code> returns a number (millions for real TPC-H)</li><li><code>explain()</code> on the GROUP BY query shows <code>ParquetExec</code> with <code>s3://</code> paths and pushed <code>l_shipdate</code> predicate</li><li>You can tell Professor Grot: <em>I registered the S3 object store, registered Parquet, and ran SQL end-to-end</em></li></ol>")}

          <h3 id="df-odyssey-bridge">9. Complete bridge: DataFusion ↔ Odyssey paper</h3>
          <table class="docs-table">
            <thead><tr><th>Professor / DataFusion topic</th><th>Odyssey paper equivalent</th><th>Your one-liner</th></tr></thead>
            <tbody>
              <tr><td>{SESSION_CTX} + catalog</td><td>SQL entry point → {STOCK} logical planner</td><td>"Same SQL front door, different physical planner"</td></tr>
              <tr><td>{LISTING_TABLE} scan {PARQUET} on S3</td><td>{STAGE} 1 scan operator, GZIP Parquet, &lt;1GB files</td><td>"Odyssey scans the same file format DataFusion documents"</td></tr>
              <tr><td>{PUSHDOWN} + {PROJECTION}</td><td>Scan reads metadata first, only necessary columns</td><td>"Engine efficiency inside each {WORKER}"</td></tr>
              <tr><td>{OBJECT_STORE} ranged GET</td><td>Fetch time in cost model; {THROTTLE} above ~5500 req/s</td><td>"Odyssey models the S3 latency DataFusion tries to hide with caching"</td></tr>
              <tr><td>GZIP decode → {ARROW}</td><td>Process time in cost model</td><td>"Decode is CPU — not just network"</td></tr>
              <tr><td>Single-process execution</td><td>Many {LAMBDA}s + S3 shuffle between {STAGE}s</td><td>"Odyssey parallelizes what DataFusion does in one box"</td></tr>
              <tr><td>{EXEC_PLAN} operators</td><td>Hybrid interpreted + {JIT} scan/join/agg</td><td>"Same operator vocabulary, serverless packaging"</td></tr>
              <tr><td>No automatic worker sizing</td><td>{IPE} planner + {PARETO} frontier</td><td>"Odyssey's main contribution is planning at scale"</td></tr>
            </tbody>
          </table>

          <h3 id="df-research-plan">9.5 Meeting update — DataFusion cost-model task</h3>
          <p>The follow-up work is to treat {DATAFUSION} as the execution engine behind Odyssey, then calibrate Odyssey's cost model for it. Keep the planner algorithm, replace the custom engine where possible, and measure how DataFusion behaves for the operator fragments the planner may choose.</p>
          {exbox("Correct mental model", f"<p>{DATAFUSION} is the fast execution backend: it can run scans, filters, joins, aggregations, sorts, and partitions once given a plan fragment. It is <strong>not</strong> the Odyssey planner. Ballista has its own distributed planner, but the recommended starting point is smaller: run local DataFusion operators, measure them, and fit the constants Odyssey needs.</p>")}
          <table class="docs-table">
            <thead><tr><th>Term</th><th>Meaning</th><th>How to measure first</th></tr></thead>
            <tbody>
              <tr><td><strong>T0 spawn</strong></td><td>Time to start a worker / Lambda</td><td>Ignore locally first; add when testing Lambda</td></tr>
              <tr><td><strong>T1 fetch</strong></td><td>Input read time from local disk or S3</td><td>Bytes read vs time; S3 only changes this term initially</td></tr>
              <tr><td><strong>T2 process</strong></td><td>Operator runtime after data is available</td><td>Benchmark scan, filter, group by, join, sort across data sizes</td></tr>
              <tr><td><strong>T3 write</strong></td><td>Output write time</td><td>Bytes written vs time</td></tr>
            </tbody>
          </table>
          {plain("First benchmark loop", "<ol><li>Generate local Parquet or Arrow files at multiple sizes.</li><li>Run one simple DataFusion query per operator: scan, filter, group by, then join and sort.</li><li>Record runtime in CSV or JSON.</li><li>Fit the simplest model first, usually linear or piecewise linear.</li><li>Repeat with fixed core counts: start with one core, then vary cores after the one-core model works.</li></ol>")}
          {recap("Research task takeaway", f"<p>The first useful deliverable is not a full distributed system. It is a small benchmark harness plus plots showing how {DATAFUSION} runtime changes with operator type, data size, and core count. Those constants become the DataFusion-backed cost model for Odyssey.</p>")}

          <h3 id="df-mistakes">10. Things people get wrong (read before the meeting)</h3>
          <p>These come up often when reading DataFusion docs quickly. Know the right column before the meeting.</p>
          <table class="docs-table">
            <thead><tr><th>Wrong belief</th><th>Truth</th></tr></thead>
            <tbody>
              <tr><td>"DataFusion is a database server I install"</td><td>It is a <strong>library</strong> — you embed it in Python/Rust code</td></tr>
              <tr><td>"S3 is mounted like a disk"</td><td>Every read is an explicit <strong>GET</strong> network call via {OBJECT_STORE}</td></tr>
              <tr><td>"Parquet and Arrow are the same thing"</td><td>{PARQUET} = on disk, compressed; {ARROW} = in RAM, for compute</td></tr>
              <tr><td>"Scan reads the whole file always"</td><td>Footer + stats → skip row groups; {PROJECTION} → skip columns</td></tr>
              <tr><td>"Odyssey uses DataFusion's planner"</td><td>Odyssey uses {STOCK} (HyperDB) for logical plan + its own {IPE} serverless planner</td></tr>
              <tr><td>"More threads = more Lambdas"</td><td>Threads = inside one {LAMBDA}; {WORKER}s = separate {LAMBDA}s (see Foundations section)</td></tr>
            </tbody>
          </table>

          <h3 id="df-prof-answers">12. Professor Grot's homework — full written answers</h3>
          <p>Copy these explanations into your own words in the meeting. Each answer is self-contained.</p>
          {answerbox("Homework 1: File push/pull from object store in DataFusion", f"<p><strong>Pull (GET):</strong> DataFusion reads Parquet through the Rust <code>object_store</code> crate (S3, GCS, Azure, local). After <code>register_object_store('s3://', AmazonS3(...))</code>, any <code>s3://bucket/path</code> uses HTTP <strong>GET</strong> with byte ranges — footer first (schema + row group stats), then only column chunks needed after {PUSHDOWN} and {PROJECTION}. Official docs: must register generic <code>s3://</code> prefix, not <code>s3</code> or <code>s3://bucket-name</code>.</p><p><strong>Push (PUT):</strong> Writes use PUT — <code>write_parquet(plan, 's3://bucket/output/')</code>, <code>INSERT INTO</code>, or COPY sinks upload new objects. Odyssey's shuffle is the same mechanism at scale: each {STAGE} PUTs {PARTITION} files for the next {STAGE} to GET.</p><p><strong>List (LIST):</strong> {LISTING_TABLE} LISTs a prefix to discover <code>*.parquet</code> files before planning. {CACHE_MGR} caches LIST results and per-file metadata (official docs cite this as critical for disaggregated/object storage).</p>")}
          {answerbox("Homework 2: Parquet and Apache Arrow file structure", f"<p><strong>Parquet (on disk):</strong> Columnar file format. Hierarchy: file → {ROW_GROUP}s → column chunks → pages → footer (Thrift metadata). Encodings include dictionary, RLE, plain. Footer stores min/max statistics per chunk — enables {PUSHDOWN} (skip row groups) and {PROJECTION} (skip columns). Odyssey eval uses GZIP-compressed Parquet on S3, &lt;1 GB per file. DataFusion's reader supports late materialization, bloom filters, and nested types (per SIGMOD DataFusion paper).</p><p><strong>Arrow (in memory):</strong> Columnar compute format. After GET + decompress + decode, data becomes <strong>column arrays</strong> in {RECORD_BATCH}es (same row count per batch). All DataFusion operators (FilterExec, HashJoinExec, AggregateExec) run on {ARROW} — vectorized, not row-by-row. Parquet = storage suitcase; Arrow = clothes laid on the bed for fast sorting.</p>")}
          {answerbox("Homework 3: Run SQL on S3 Parquet with DataFusion", "<p>Three-step recipe: (1) <code>SessionContext()</code>. (2) <code>register_object_store('s3://', AmazonS3(...))</code> then <code>register_parquet('tablename', 's3://bucket/path/')</code>. (3) <code>ctx.sql('SELECT ... FROM tablename WHERE ...').show()</code>. Use <code>.explain()</code> to verify ParquetExec and pushed predicates. Exercise A on local disk proves the same flow without AWS; Exercise B above is the S3 version.</p>")}

          <h3 id="df-meeting-cheat">13. Meeting script — what to say (full sentences)</h3>
          <div class="check-box">
            <h4>Opening (30 seconds)</h4>
            <p>"I went through the DataFusion architecture as you suggested. I focused on three things: the object-store push/pull mechanism for reading Parquet from S3, the Parquet and Arrow columnar structure, and running a SQL query end-to-end on S3 Parquet with <code>SessionContext</code>, <code>register_object_store</code>, and <code>register_parquet</code>."</p>
            <h4>If asked about architecture</h4>
            <p>"DataFusion is an embeddable Rust query engine. The entry point is {SESSION_CTX}: it parses SQL with sqlparser, builds a {LOGICAL_PLAN}, optimizes with predicate and projection pushdown, lowers to a physical {EXEC_PLAN}, and executes on {ARROW} {RECORD_BATCH}es. Data comes from {TABLE_PROVIDER} implementations like {LISTING_TABLE} for Parquet directories. Remote files go through the {OBJECT_STORE} trait — GET for pull reads, PUT for writes, LIST for discovery. {CACHE_MGR} caches listings and file metadata, which matters on S3."</p>
            <h4>If asked about push/pull</h4>
            <p>"Pull is ranged GET requests — read the Parquet footer first for schema and statistics, then fetch only the column chunks for row groups that survive predicate pushdown. Push is PUT when writing query output with <code>write_parquet</code> or INSERT. List discovers files under an S3 prefix before planning. I register the store once with <code>register_object_store('s3://', AmazonS3(...))</code> — the official docs require the generic <code>s3://</code> prefix, not a bucket-specific one."</p>
            <h4>If asked about Parquet vs Arrow</h4>
            <p>"Parquet is the on-disk format: row groups, column chunks, pages, footer with min/max stats. Arrow is the in-memory format: column arrays bundled into record batches. DataFusion decodes Parquet encodings like dictionary and RLE into Arrow, then runs vectorized operators."</p>
            <h4>If asked about the exercise</h4>
            <p>"I created a SessionContext, registered the S3 object store, registered a Parquet table pointing at <code>s3://bucket/path/</code>, and ran <code>ctx.sql('SELECT ...').show()</code>. Locally I first tested with a small Parquet file on disk — same API minus register_object_store."</p>
            <h4>Connecting to Odyssey</h4>
            <p>"Odyssey uses the same Parquet-on-S3 data plane but adds serverless planning: how many {LAMBDA}s per {STAGE}, memory, partitions, and {PARETO} cost/latency trade-offs. DataFusion taught me what happens inside one engine; Odyssey decides how many engines and how big."</p>
          </div>

          <h3 id="df-quiz">14. Quiz with answers (read question, then answer below)</h3>
          {answerbox("Q1: What three object-store operations does DataFusion use?", f"<p><strong>Answer:</strong> <strong>GET</strong> (pull byte ranges from S3), <strong>PUT</strong> (write output files), <strong>LIST</strong> (discover which files exist under a prefix). Parquet reads are mostly GETs; {LISTING_TABLE} needs LIST first.</p>")}
          {answerbox("Q2: Why read the Parquet footer before column data?", f"<p><strong>Answer:</strong> The footer contains the schema, byte offsets of every {ROW_GROUP} and column chunk, and min/max statistics. The planner uses it to decide which byte ranges to GET — without reading the whole file.</p>")}
          {answerbox(f"Q3: What is the difference between {PARQUET} and {ARROW}?", f"<p><strong>Answer:</strong> {PARQUET} is compressed columnar storage <strong>on disk/S3</strong>. {ARROW} is columnar layout <strong>in RAM</strong> for fast vectorized compute. DataFusion decodes Parquet → Arrow, then runs operators.</p>")}
          {answerbox("Q4: What does register_object_store('s3://', ...) do?", "<p><strong>Answer:</strong> It registers an S3 client for all paths starting with <code>s3://</code>. Without it, DataFusion cannot GET/LIST/PUT S3 URLs. The prefix must include slashes: <code>s3://</code> not <code>s3</code>.</p>")}
          {answerbox(f"Q5: What does {PUSHDOWN} save?", "<p><strong>Answer:</strong> Network bytes and CPU. Filters applied during Parquet scan skip entire row groups (via stats) and avoid decoding rows that would be thrown away anyway.</p>")}
          {answerbox("Q6: What does Odyssey plan that DataFusion does not?", f"<p><strong>Answer:</strong> Per-{STAGE} <strong>{WORKER} count</strong>, <strong>Lambda memory</strong>, <strong>{PARTITION} count</strong>, <strong>S3 storage class</strong>, and {PARETO} trade-offs between cost and latency. DataFusion assumes one process; Odyssey chooses hundreds of {LAMBDA}s.</p>")}
          {answerbox(f"Q7: Why does Odyssey model {THROTTLE}?", f"<p><strong>Answer:</strong> When hundreds of {LAMBDA}s issue parallel GETs/PUTs, S3 slows down (stragglers). Ignoring {THROTTLE} causes &gt;40% latency prediction error in the paper. DataFusion's {CACHE_MGR} helps one process; Odyssey must model fleet-wide contention.</p>")}

          {recap("You are done when…", f"<p>You can explain (without notes): what {SESSION_CTX} does; how GET/LIST/PUT work; what a {ROW_GROUP} is; why footer-first reads matter; the difference between {PARQUET} and {ARROW}; the three lines of the S3 exercise; how that connects to Odyssey {STAGE}s and {WORKER}s. That is 100% of Professor Grot's DataFusion prep.</p>")}

          <nav class="page-nav">
            <a href="#foundations" class="page-nav-link"><div class="page-nav-label">Previous</div><div class="page-nav-title">Workers &amp; Threads</div></a>
            <a href="#landscape" class="page-nav-link" style="text-align:right;margin-left:auto"><div class="page-nav-label">Next</div><div class="page-nav-title">The Landscape</div></a>
          </nav>
        </section>'''
