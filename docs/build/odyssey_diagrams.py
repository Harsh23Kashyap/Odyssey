"""SVG diagrams for Odyssey learner."""

def fig(caption, svg):
    return f'''<figure class="diagram-wrap">
  <figcaption>{caption}</figcaption>
  {svg}
</figure>'''


def svg_pareto_intro():
    return fig("Diagram: Cost vs latency. Gray dots are dominated (someone is cheaper AND faster). Blue curve = Pareto-optimal plans. Green star = knee point.", '''
  <svg viewBox="0 0 520 280" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="280" fill="#FAFBFC"/>
    <text x="260" y="24" text-anchor="middle" font-size="13" font-weight="700" fill="#1F2937">Why planning matters: same query, wildly different outcomes</text>
    <line x1="60" y1="230" x2="480" y2="230" stroke="#9CA3AF" stroke-width="1.5"/>
    <line x1="60" y1="230" x2="60" y2="50" stroke="#9CA3AF" stroke-width="1.5"/>
    <text x="270" y="260" text-anchor="middle" font-size="11" fill="#6B7280">Cost ($) -- cheaper left</text>
    <text x="24" y="140" text-anchor="middle" font-size="11" fill="#6B7280" transform="rotate(-90 24 140)">Latency -- faster up</text>
    <circle cx="120" cy="80" r="5" fill="#DC2626" opacity="0.7"/><text x="130" y="84" font-size="9" fill="#DC2626">fast, expensive</text>
    <circle cx="400" cy="190" r="5" fill="#DC2626" opacity="0.7"/><text x="350" y="204" font-size="9" fill="#DC2626">slow, cheap</text>
    <circle cx="280" cy="130" r="5" fill="#9CA3AF"/><text x="290" y="134" font-size="9" fill="#6B7280">dominated (bad)</text>
    <circle cx="200" cy="160" r="5" fill="#9CA3AF"/>
    <circle cx="350" cy="100" r="5" fill="#9CA3AF"/>
    <path d="M100 95 Q180 110 240 125 T420 185" fill="none" stroke="#2563EB" stroke-width="2.5"/>
    <text x="430" y="178" font-size="10" font-weight="600" fill="#2563EB">Pareto frontier</text>
    <polygon points="220,118 226,130 214,130" fill="#16A34A"/>
    <circle cx="220" cy="124" r="8" fill="none" stroke="#16A34A" stroke-width="2"/>
    <text x="232" y="128" font-size="10" font-weight="700" fill="#16A34A">Knee</text>
    <rect x="340" y="48" width="160" height="52" rx="6" fill="#EFF6FF" stroke="#BFDBFE"/>
    <text x="420" y="68" text-anchor="middle" font-size="9" fill="#1E40AF">TPC-H Q4 @ 1TB</text>
    <text x="420" y="84" text-anchor="middle" font-size="9" fill="#1E40AF">50x latency, 1000x cost spread</text>
  </svg>''')


def svg_landscape_three():
    return fig("Diagram: Three ways to run analytics in the cloud. Odyssey targets the serverless column but adds automatic planning.", '''
  <svg viewBox="0 0 720 220" xmlns="http://www.w3.org/2000/svg">
    <rect width="720" height="220" fill="#FAFBFC"/>
    <rect x="30" y="40" width="200" height="150" rx="10" fill="#FFF" stroke="#6B7280" stroke-width="1.5"/>
    <rect x="40" y="55" width="30" height="30" rx="4" fill="#E5E7EB"/><rect x="75" y="55" width="30" height="30" rx="4" fill="#E5E7EB"/><rect x="110" y="55" width="30" height="30" rx="4" fill="#E5E7EB"/>
    <rect x="40" y="90" width="30" height="30" rx="4" fill="#E5E7EB"/><rect x="75" y="90" width="30" height="30" rx="4" fill="#D1D5DB"/><rect x="110" y="90" width="30" height="30" rx="4" fill="#E5E7EB"/>
    <text x="130" y="145" text-anchor="middle" font-size="12" font-weight="700" fill="#374151">VM Cluster</text>
    <text x="130" y="162" text-anchor="middle" font-size="9" fill="#6B7280">Always-on Spark/Presto</text>
    <text x="130" y="176" text-anchor="middle" font-size="9" fill="#6B7280">Pay when idle</text>
    <rect x="260" y="40" width="200" height="150" rx="10" fill="#FFF" stroke="#D97706" stroke-width="1.5"/>
    <rect x="310" y="70" width="100" height="60" rx="30" fill="#FFFBEB" stroke="#FDE68A"/>
    <text x="360" y="105" text-anchor="middle" font-size="20" fill="#D97706">?</text>
    <text x="360" y="145" text-anchor="middle" font-size="12" font-weight="700" fill="#374151">QaaS (Athena)</text>
    <text x="360" y="162" text-anchor="middle" font-size="9" fill="#6B7280">Black-box SQL</text>
    <text x="360" y="176" text-anchor="middle" font-size="9" fill="#6B7280">Opaque bill</text>
    <rect x="490" y="40" width="200" height="150" rx="10" fill="#FFF" stroke="#2563EB" stroke-width="2"/>
    <circle cx="540" cy="85" r="12" fill="#DBEAFE" stroke="#2563EB"/><circle cx="590" cy="85" r="12" fill="#DBEAFE" stroke="#2563EB"/>
    <circle cx="640" cy="85" r="12" fill="#DBEAFE" stroke="#2563EB"/>
    <rect x="555" y="105" width="70" height="24" rx="4" fill="#FEF3C7" stroke="#F59E0B"/>
    <text x="590" y="121" text-anchor="middle" font-size="9" font-weight="600" fill="#92400E">S3</text>
    <path d="M540 97 V105 M590 97 V105 M640 97 V105" stroke="#2563EB" stroke-width="1" stroke-dasharray="3 2"/>
    <text x="590" y="145" text-anchor="middle" font-size="12" font-weight="700" fill="#2563EB">Serverless + Odyssey</text>
    <text x="590" y="162" text-anchor="middle" font-size="9" fill="#6B7280">Lambda workers + S3 shuffle</text>
    <text x="590" y="176" text-anchor="middle" font-size="9" fill="#16A34A">Auto Pareto planning</text>
  </svg>''')


def svg_exponential_search():
    return fig("Diagram: Plan space explodes with each stage. 2 stages x 12 options each = 144 plans. Real queries: millions to billions.", '''
  <svg viewBox="0 0 520 300" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="300" fill="#FAFBFC"/>
    <text x="260" y="28" text-anchor="middle" font-size="13" font-weight="700" fill="#1F2937">Exponential plan space</text>
    <rect x="220" y="45" width="80" height="36" rx="6" fill="#2563EB"/><text x="260" y="68" text-anchor="middle" font-size="11" fill="#FFF" font-weight="600">Query</text>
    <line x1="260" y1="81" x2="260" y2="100" stroke="#2563EB" stroke-width="2"/>
    <rect x="180" y="100" width="160" height="32" rx="6" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="260" y="121" text-anchor="middle" font-size="10" fill="#1E40AF">Stage 1: 12 configs</text>
    <line x1="140" y1="132" x2="140" y2="155" stroke="#6B7280"/><line x1="260" y1="132" x2="260" y2="155" stroke="#6B7280"/><line x1="380" y1="132" x2="380" y2="155" stroke="#6B7280"/>
    <rect x="90" y="155" width="100" height="28" rx="4" fill="#F3F4F6" stroke="#D1D5DB"/><text x="140" y="173" text-anchor="middle" font-size="9">w=10,m=2G</text>
    <rect x="210" y="155" width="100" height="28" rx="4" fill="#F3F4F6" stroke="#D1D5DB"/><text x="260" y="173" text-anchor="middle" font-size="9">w=100,m=8G</text>
    <rect x="330" y="155" width="100" height="28" rx="4" fill="#F3F4F6" stroke="#D1D5DB"/><text x="380" y="173" text-anchor="middle" font-size="9">... 9 more</text>
    <text x="260" y="200" text-anchor="middle" font-size="10" fill="#6B7280">each branches to Stage 2 (x12 again)</text>
    <rect x="160" y="215" width="200" height="36" rx="6" fill="#FEE2E2" stroke="#DC2626"/>
    <text x="260" y="238" text-anchor="middle" font-size="12" font-weight="700" fill="#DC2626">144 combined plans (toy)</text>
    <rect x="120" y="265" width="280" height="28" rx="6" fill="#FEF3C7" stroke="#F59E0B"/>
    <text x="260" y="283" text-anchor="middle" font-size="10" font-weight="600" fill="#92400E">Real Q4 @ 1TB: 1,000,000+ | 10 stages: 10,000,000,000+</text>
  </svg>''')


def svg_serverless_shuffle():
    return fig("Diagram: Lambdas cannot talk directly. Every stage writes to S3; the next stage reads from S3. This is why storage choices matter.", '''
  <svg viewBox="0 0 520 200" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="200" fill="#FAFBFC"/>
    <rect x="40" y="70" width="100" height="60" rx="8" fill="#DBEAFE" stroke="#2563EB"/>
    <text x="90" y="95" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Lambda</text>
    <text x="90" y="112" text-anchor="middle" font-size="9" fill="#3B82F6">Stage 1 scan</text>
    <path d="M140 100 H175" stroke="#2563EB" stroke-width="2" marker-end="url(#arrB)"/>
    <rect x="175" y="55" width="170" height="90" rx="8" fill="#FEF3C7" stroke="#F59E0B"/>
    <text x="260" y="85" text-anchor="middle" font-size="11" font-weight="700" fill="#92400E">Amazon S3</text>
    <text x="260" y="102" text-anchor="middle" font-size="9" fill="#B45309">500 partition files</text>
    <text x="260" y="118" text-anchor="middle" font-size="9" fill="#B45309">Standard or One Zone</text>
    <path d="M345 100 H380" stroke="#2563EB" stroke-width="2" marker-end="url(#arrB)"/>
    <rect x="380" y="70" width="100" height="60" rx="8" fill="#DBEAFE" stroke="#2563EB"/>
    <text x="430" y="95" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Lambda</text>
    <text x="430" y="112" text-anchor="middle" font-size="9" fill="#3B82F6">Stage 2 join</text>
    <path d="M90 130 Q260 175 430 130" fill="none" stroke="#DC2626" stroke-width="1.5" stroke-dasharray="6 4"/>
    <text x="260" y="168" text-anchor="middle" font-size="9" fill="#DC2626">No direct Lambda-to-Lambda link (dashed = not allowed)</text>
    <defs><marker id="arrB" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#2563EB"/></marker></defs>
  </svg>''')


def svg_cold_start_s3():
    return fig("Diagram: Two main surprises at runtime. Cold start = boot delay. S3 throttling = queue when too many requests.", '''
  <svg viewBox="0 0 520 240" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="240" fill="#FAFBFC"/>
    <text x="130" y="28" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">Cold start</text>
    <rect x="30" y="45" width="200" height="16" rx="3" fill="#E5E7EB"/>
    <rect x="30" y="45" width="60" height="16" rx="3" fill="#DC2626"><animate attributeName="width" values="20;60;60" dur="3s" repeatCount="indefinite"/></rect>
    <text x="130" y="78" text-anchor="middle" font-size="9" fill="#6B7280">boot container (extra delay)</text>
    <rect x="30" y="90" width="200" height="16" rx="3" fill="#16A34A"/>
    <text x="130" y="118" text-anchor="middle" font-size="9" fill="#6B7280">actual work (warm)</text>
    <text x="390" y="28" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">S3 throttling</text>
    <rect x="290" y="50" width="200" height="80" rx="6" fill="#FEF3C7" stroke="#F59E0B"/>
    <circle cx="320" cy="75" r="6" fill="#2563EB"/><circle cx="350" cy="75" r="6" fill="#2563EB"/><circle cx="380" cy="75" r="6" fill="#2563EB"/>
    <circle cx="410" cy="75" r="6" fill="#2563EB"/><circle cx="440" cy="75" r="6" fill="#2563EB"/><circle cx="470" cy="75" r="6" fill="#2563EB"/>
    <text x="390" y="105" text-anchor="middle" font-size="9" fill="#92400E">1000+ concurrent reads</text>
    <rect x="310" y="115" width="160" height="10" rx="2" fill="#DC2626" opacity="0.6"/>
    <text x="390" y="145" text-anchor="middle" font-size="9" fill="#DC2626">some requests wait (stragglers)</text>
    <rect x="80" y="175" width="360" height="48" rx="8" fill="#FEE2E2" stroke="#FECACA"/>
    <text x="260" y="196" text-anchor="middle" font-size="10" fill="#991B1B">Ignore both in planner: up to 2x wrong cost pick</text>
    <text x="260" y="212" text-anchor="middle" font-size="9" fill="#991B1B">Q9: 1506 workers, 44 cold starts in one run</text>
  </svg>''')


def svg_neighbor_confined():
    return fig("Diagram: Worker count in Stage 2 (500) forces Stage 1 to write 500 partitions (H5). Stage 3 memory size does NOT change that 500.", '''
  <svg viewBox="0 0 520 200" xmlns="http://www.w3.org/2000/svg">
    <rect x="30" y="60" width="120" height="80" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="90" y="88" text-anchor="middle" font-size="11" font-weight="700" fill="#1E40AF">Stage 1</text>
    <text x="90" y="105" text-anchor="middle" font-size="9" fill="#3B82F6">writes 500 files</text>
    <text x="90" y="128" text-anchor="middle" font-size="8" fill="#6B7280">neighbor link</text>
    <rect x="200" y="60" width="120" height="80" rx="8" fill="#2563EB"/>
    <text x="260" y="88" text-anchor="middle" font-size="11" font-weight="700" fill="#FFF">Stage 2</text>
    <text x="260" y="108" text-anchor="middle" font-size="12" font-weight="800" fill="#BFDBFE">500 workers</text>
    <rect x="370" y="60" width="120" height="80" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="430" y="88" text-anchor="middle" font-size="11" font-weight="700" fill="#1E40AF">Stage 3</text>
    <text x="430" y="105" text-anchor="middle" font-size="9" fill="#3B82F6">reads 500 parts</text>
    <path d="M150 100 H200" stroke="#16A34A" stroke-width="2" marker-end="url(#arrG)"/>
    <path d="M320 100 H370" stroke="#16A34A" stroke-width="2" marker-end="url(#arrG)"/>
    <text x="260" y="165" text-anchor="middle" font-size="10" fill="#16A34A">p1 = w2 = 500 (partition alignment)</text>
    <text x="430" y="50" text-anchor="middle" font-size="9" fill="#9CA3AF">2GB vs 8GB Lambda: same 500 count</text>
    <defs><marker id="arrG" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#16A34A"/></marker></defs>
  </svg>''')


def svg_incremental_search():
    return fig("Diagram: Incremental Pareto search. After each stage, discard dominated plans. Space stays ~1000 instead of billions.", '''
  <svg viewBox="0 0 520 280" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="280" fill="#FAFBFC"/>
    <rect x="40" y="40" width="100" height="50" rx="6" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="90" y="62" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Stage 1</text>
    <text x="90" y="78" text-anchor="middle" font-size="9" fill="#6B7280">12 configs</text>
    <path d="M90 90 V110" stroke="#2563EB" stroke-width="2" marker-end="url(#arrP)"/>
    <rect x="40" y="110" width="100" height="36" rx="6" fill="#DBEAFE" stroke="#2563EB"/>
    <text x="90" y="132" text-anchor="middle" font-size="9" font-weight="600" fill="#1E40AF">Pareto prune</text>
    <path d="M90 146 V166" stroke="#2563EB" stroke-width="2"/>
    <rect x="40" y="166" width="100" height="50" rx="6" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="90" y="188" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Stage 2</text>
    <text x="90" y="204" text-anchor="middle" font-size="9" fill="#6B7280">extend + prune</text>
    <path d="M140 191 H200" stroke="#2563EB" stroke-width="2" marker-end="url(#arrP)"/>
    <rect x="200" y="166" width="100" height="50" rx="6" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="250" y="188" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Stage 3</text>
    <text x="250" y="204" text-anchor="middle" font-size="9" fill="#6B7280">...</text>
    <path d="M300 191 H360" stroke="#2563EB" stroke-width="2"/>
    <rect x="360" y="150" width="130" height="80" rx="8" fill="#16A34A"/>
    <text x="425" y="178" text-anchor="middle" font-size="11" font-weight="700" fill="#FFF">~1000 configs</text>
    <text x="425" y="198" text-anchor="middle" font-size="9" fill="#DCFCE7">stable size</text>
    <rect x="200" y="40" width="290" height="90" rx="8" fill="#FEE2E2" stroke="#FECACA"/>
    <text x="345" y="68" text-anchor="middle" font-size="11" font-weight="700" fill="#991B1B">Exhaustive (without incremental)</text>
    <text x="345" y="88" text-anchor="middle" font-size="10" fill="#991B1B">10 stages: 10,000,000,000+ configs</text>
    <text x="345" y="108" text-anchor="middle" font-size="9" fill="#991B1B">OOM on large EC2</text>
    <defs><marker id="arrP" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#2563EB"/></marker></defs>
  </svg>''')


def svg_pareto_frontier_detail():
    return fig("Diagram: Paper Fig 5 style. Blue dots = predicted Pareto plans. Dominated configs pruned away. Knee balances cost and latency.", '''
  <svg viewBox="0 0 520 300" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="300" fill="#FAFBFC"/>
    <line x1="70" y1="250" x2="480" y2="250" stroke="#9CA3AF"/><line x1="70" y1="250" x2="70" y2="40" stroke="#9CA3AF"/>
    <text x="275" y="285" text-anchor="middle" font-size="11" fill="#6B7280">Cost ($)</text>
    <text x="35" y="145" text-anchor="middle" font-size="11" fill="#6B7280" transform="rotate(-90 35 145)">Latency (sec)</text>
    <circle cx="130" cy="70" r="4" fill="#2563EB"/><circle cx="160" cy="85" r="4" fill="#2563EB"/>
    <circle cx="195" cy="100" r="4" fill="#2563EB"/><circle cx="240" cy="120" r="4" fill="#2563EB"/>
    <circle cx="290" cy="145" r="5" fill="#16A34A" stroke="#14532D" stroke-width="2"/>
    <circle cx="340" cy="170" r="4" fill="#2563EB"/><circle cx="400" cy="210" r="4" fill="#2563EB"/>
    <path d="M120 65 L160 82 L195 98 L240 118 L290 142 L340 168 L400 208" fill="none" stroke="#2563EB" stroke-width="2"/>
    <circle cx="220" cy="160" r="4" fill="#D1D5DB"/><circle cx="280" cy="100" r="4" fill="#D1D5DB"/>
    <text x="300" y="95" font-size="9" fill="#9CA3AF">pruned</text>
    <rect x="380" y="50" width="120" height="55" rx="6" fill="#FFF" stroke="#E5E7EB"/>
    <text x="440" y="72" text-anchor="middle" font-size="9" fill="#374151">Athena (single point)</text>
    <circle cx="440" cy="92" r="5" fill="#D97706"/>
    <text x="290" y="135" font-size="9" font-weight="700" fill="#16A34A">Knee</text>
    <text x="260" y="30" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">TPC-H Q4 Pareto frontier (SF1K)</text>
  </svg>''')


def svg_worker_time():
    return fig("Diagram: One Lambda's time budget. Total t = invoke + max(fetch, process) + write output to S3.", '''
  <svg viewBox="0 0 520 160" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="160" fill="#FAFBFC"/>
    <text x="260" y="28" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">Worker time breakdown</text>
    <rect x="40" y="50" width="50" height="40" rx="4" fill="#F59E0B"/><text x="65" y="75" text-anchor="middle" font-size="9" fill="#FFF">invoke</text>
    <rect x="95" y="50" width="120" height="40" rx="4" fill="#2563EB"/><text x="155" y="68" text-anchor="middle" font-size="9" fill="#FFF">fetch from S3</text>
    <rect x="95" y="50" width="90" height="40" rx="4" fill="#1D4ED8" opacity="0.5"/>
    <rect x="220" y="50" width="140" height="40" rx="4" fill="#16A34A"/><text x="290" y="68" text-anchor="middle" font-size="9" fill="#FFF">process (scan/join)</text>
    <rect x="365" y="50" width="115" height="40" rx="4" fill="#7C3AED"/><text x="422" y="68" text-anchor="middle" font-size="9" fill="#FFF">write to S3</text>
    <text x="65" y="110" text-anchor="middle" font-size="8" fill="#6B7280">40ms+</text>
    <text x="155" y="110" text-anchor="middle" font-size="8" fill="#6B7280">300MB/s then 70MB/s</text>
    <text x="290" y="110" text-anchor="middle" font-size="8" fill="#6B7280">decompress+op</text>
    <text x="422" y="110" text-anchor="middle" font-size="8" fill="#6B7280">compress+upload</text>
    <text x="260" y="140" text-anchor="middle" font-size="9" fill="#374151">fetch and process overlap: take max(fetch, process)</text>
  </svg>''')


def svg_hybrid_timeline():
    return fig("Diagram: Hybrid execution timeline. Interpreted scan runs immediately while join/agg compile in parallel - no idle gap.", '''
  <svg viewBox="0 0 520 220" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="220" fill="#FAFBFC"/>
    <text x="260" y="24" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">Hybrid execution (Q4 example)</text>
    <text x="80" y="55" font-size="10" fill="#6B7280">Scan</text>
    <rect x="120" y="42" width="200" height="22" rx="4" fill="#F59E0B"/><text x="220" y="57" text-anchor="middle" font-size="9" fill="#FFF">interpreted (runs now)</text>
    <text x="80" y="95" font-size="10" fill="#6B7280">Compile</text>
    <rect x="120" y="82" width="200" height="22" rx="4" fill="#E5E7EB" stroke="#9CA3AF" stroke-dasharray="4 2"/>
    <text x="220" y="97" text-anchor="middle" font-size="9" fill="#6B7280">JIT join+agg (background)</text>
    <text x="80" y="135" font-size="10" fill="#6B7280">Join</text>
    <rect x="320" y="122" width="160" height="22" rx="4" fill="#2563EB"/><text x="400" y="137" text-anchor="middle" font-size="9" fill="#FFF">compiled join</text>
    <text x="80" y="175" font-size="10" fill="#6B7280">Agg</text>
    <rect x="400" y="162" width="80" height="22" rx="4" fill="#16A34A"/><text x="440" y="177" text-anchor="middle" font-size="9" fill="#FFF">compiled</text>
    <line x1="120" y1="200" x2="480" y2="200" stroke="#D1D5DB"/>
    <text x="120" y="215" font-size="8" fill="#9CA3AF">0s</text><text x="310" y="215" font-size="8" fill="#9CA3AF">8s (scan done)</text><text x="470" y="215" font-size="8" fill="#9CA3AF">end</text>
    <path d="M320 53 V75" stroke="#16A34A" stroke-width="1.5" stroke-dasharray="3 2"/>
    <text x="330" y="70" font-size="8" fill="#16A34A">compile done</text>
  </svg>''')


def svg_operators_flow():
    return fig("Diagram: Three operator types in Odyssey. Data always flows through S3 between stages.", '''
  <svg viewBox="0 0 520 180" xmlns="http://www.w3.org/2000/svg">
    <rect x="20" y="50" width="130" height="80" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="85" y="78" text-anchor="middle" font-size="11" font-weight="700" fill="#1E40AF">SCAN</text>
    <text x="85" y="95" text-anchor="middle" font-size="8" fill="#6B7280">Parquet columns</text>
    <text x="85" y="108" text-anchor="middle" font-size="8" fill="#6B7280">from S3 tables</text>
    <path d="M150 90 H175" stroke="#F59E0B" stroke-width="2" marker-end="url(#arrO)"/>
    <rect x="175" y="65" width="70" height="50" rx="6" fill="#FEF3C7" stroke="#F59E0B"/>
    <text x="210" y="95" text-anchor="middle" font-size="10" font-weight="700" fill="#92400E">S3</text>
    <path d="M245 90 H270" stroke="#F59E0B" stroke-width="2"/>
    <rect x="270" y="50" width="130" height="80" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="335" y="78" text-anchor="middle" font-size="11" font-weight="700" fill="#1E40AF">JOIN</text>
    <text x="335" y="95" text-anchor="middle" font-size="8" fill="#6B7280">hash partition</text>
    <path d="M400 90 H425" stroke="#F59E0B" stroke-width="2"/>
    <rect x="425" y="65" width="70" height="50" rx="6" fill="#FEF3C7" stroke="#F59E0B"/>
    <text x="460" y="95" text-anchor="middle" font-size="10" font-weight="700" fill="#92400E">S3</text>
    <rect x="270" y="140" width="130" height="30" rx="6" fill="#F0FDF4" stroke="#16A34A"/>
    <text x="335" y="160" text-anchor="middle" font-size="10" font-weight="600" fill="#166534">AGG (local then global)</text>
    <defs><marker id="arrO" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#F59E0B"/></marker></defs>
  </svg>''')


def svg_pipeline_flow():
    return fig("Diagram: Full Odyssey pipeline from SQL to results. Planning is under 5% of total time.", '''
  <svg viewBox="0 0 400 420" xmlns="http://www.w3.org/2000/svg">
    <rect width="400" height="420" fill="#FAFBFC"/>
    <rect x="120" y="15" width="160" height="40" rx="8" fill="#2563EB"/><text x="200" y="40" text-anchor="middle" font-size="11" fill="#FFF" font-weight="600">SQL Query</text>
    <line x1="200" y1="55" x2="200" y2="70" stroke="#2563EB" stroke-width="2"/>
    <rect x="100" y="70" width="200" height="40" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="200" y="95" text-anchor="middle" font-size="10" fill="#1E40AF">Stock planner (logical plan)</text>
    <line x1="200" y1="110" x2="200" y2="125" stroke="#2563EB" stroke-width="2"/>
    <rect x="80" y="125" width="240" height="50" rx="8" fill="#2563EB"/>
    <text x="200" y="148" text-anchor="middle" font-size="10" fill="#FFF" font-weight="600">IPE + Cost model</text>
    <text x="200" y="164" text-anchor="middle" font-size="9" fill="#BFDBFE">~1000 configs, &lt;713ms</text>
    <line x1="200" y1="175" x2="200" y2="190" stroke="#2563EB" stroke-width="2"/>
    <rect x="110" y="190" width="180" height="40" rx="8" fill="#16A34A"/>
    <text x="200" y="215" text-anchor="middle" font-size="10" fill="#FFF" font-weight="600">User picks Pareto point</text>
    <line x1="200" y1="230" x2="200" y2="245" stroke="#2563EB" stroke-width="2"/>
    <rect x="90" y="245" width="220" height="55" rx="8" fill="#FFF" stroke="#16A34A" stroke-width="2"/>
    <text x="200" y="268" text-anchor="middle" font-size="10" fill="#166534" font-weight="600">Hybrid execution engine</text>
    <text x="200" y="285" text-anchor="middle" font-size="9" fill="#6B7280">Lambda stages + S3 shuffle</text>
    <line x1="200" y1="300" x2="200" y2="315" stroke="#2563EB" stroke-width="2"/>
    <rect x="130" y="315" width="140" height="40" rx="8" fill="#F0FDF4" stroke="#16A34A"/>
    <text x="200" y="340" text-anchor="middle" font-size="11" fill="#166534" font-weight="700">Results</text>
    <rect x="60" y="370" width="280" height="36" rx="6" fill="#EFF6FF" stroke="#BFDBFE"/>
    <text x="200" y="392" text-anchor="middle" font-size="9" fill="#1E40AF">Planning &lt; 5% of end-to-end latency</text>
  </svg>''')


def svg_eval_bars():
    return fig("Diagram: Odyssey vs Athena on Q4 @ 1TB (slowest Pareto config still wins). At 10TB, Athena failed Q4 entirely.", '''
  <svg viewBox="0 0 520 260" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="260" fill="#FAFBFC"/>
    <text x="260" y="28" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">Latency comparison (lower is better)</text>
    <text x="130" y="55" text-anchor="middle" font-size="10" fill="#374151">Q4 @ 1TB</text>
    <rect x="80" y="70" width="100" height="100" rx="4" fill="#2563EB"/><text x="130" y="125" text-anchor="middle" font-size="9" fill="#FFF">Odyssey</text>
    <text x="130" y="140" text-anchor="middle" font-size="8" fill="#BFDBFE">slowest Pareto</text>
    <rect x="200" y="90" width="100" height="80" rx="4" fill="#D97706"/><text x="250" y="135" text-anchor="middle" font-size="9" fill="#FFF">Athena</text>
    <text x="130" y="185" text-anchor="middle" font-size="9" fill="#16A34A">30% faster</text>
    <text x="250" y="185" text-anchor="middle" font-size="9" fill="#6B7280">baseline</text>
    <text x="390" y="55" text-anchor="middle" font-size="10" fill="#374151">Q14 @ 10TB</text>
    <rect x="340" y="100" width="100" height="70" rx="4" fill="#2563EB"/><text x="390" y="140" text-anchor="middle" font-size="9" fill="#FFF">Odyssey</text>
    <rect x="340" y="60" width="100" height="110" rx="4" fill="#D97706" opacity="0.3" stroke="#D97706"/>
    <text x="390" y="125" text-anchor="middle" font-size="9" fill="#92400E">Athena</text>
    <text x="390" y="185" text-anchor="middle" font-size="9" font-weight="700" fill="#16A34A">7x faster</text>
    <rect x="80" y="210" width="360" height="36" rx="6" fill="#FEE2E2" stroke="#FECACA"/>
    <text x="260" y="232" text-anchor="middle" font-size="9" fill="#991B1B">Q4 @ 10TB: Athena failed (no bar)</text>
  </svg>''')


def svg_search_space_bars():
    return fig("Diagram: Search space size. Exhaustive grows exponentially with stages. Incremental stays flat around 1000.", '''
  <svg viewBox="0 0 520 220" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="220" fill="#FAFBFC"/>
    <text x="260" y="24" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">Planner search space (paper Fig 9)</text>
    <line x1="60" y1="180" x2="480" y2="180" stroke="#9CA3AF"/>
    <text x="120" y="200" text-anchor="middle" font-size="9" fill="#6B7280">3 stages</text>
    <text x="220" y="200" text-anchor="middle" font-size="9" fill="#6B7280">7 stages</text>
    <text x="320" y="200" text-anchor="middle" font-size="9" fill="#6B7280">10 stages</text>
    <rect x="90" y="120" width="60" height="60" rx="3" fill="#DC2626" opacity="0.7"/>
    <rect x="190" y="60" width="60" height="120" rx="3" fill="#DC2626"/>
    <rect x="290" y="20" width="60" height="160" rx="3" fill="#DC2626"/>
    <text x="320" y="15" text-anchor="middle" font-size="8" fill="#DC2626">10B+ OOM</text>
    <rect x="100" y="165" width="40" height="15" rx="2" fill="#16A34A"/>
    <rect x="200" y="165" width="40" height="15" rx="2" fill="#16A34A"/>
    <rect x="300" y="165" width="40" height="15" rx="2" fill="#16A34A"/>
    <text x="400" y="100" font-size="10" fill="#DC2626">Exhaustive</text>
    <text x="400" y="172" font-size="10" fill="#16A34A">Incremental (~1K)</text>
  </svg>''')


def svg_q4_stages():
    return fig("Diagram: TPC-H Q4 knee-point plan (SF1K). Different S3 tiers per stage - Standard for heavy scan, One Zone for lighter join output.", '''
  <svg viewBox="0 0 520 200" xmlns="http://www.w3.org/2000/svg">
    <rect x="20" y="50" width="140" height="100" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="90" y="75" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Stage 1 Scan</text>
    <text x="90" y="92" text-anchor="middle" font-size="9" fill="#3B82F6">many workers</text>
    <text x="90" y="108" text-anchor="middle" font-size="8" fill="#6B7280">S3 Standard out</text>
    <text x="90" y="135" text-anchor="middle" font-size="11" font-weight="800" fill="#2563EB">542 total W</text>
    <path d="M160 100 H190" stroke="#2563EB" stroke-width="2"/>
    <rect x="190" y="50" width="140" height="100" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="260" y="75" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Stage 2 Join</text>
    <text x="260" y="92" text-anchor="middle" font-size="9" fill="#3B82F6">medium workers</text>
    <text x="260" y="108" text-anchor="middle" font-size="8" fill="#6B7280">S3 One Zone out</text>
    <path d="M330 100 H360" stroke="#2563EB" stroke-width="2"/>
    <rect x="360" y="50" width="140" height="100" rx="8" fill="#F0FDF4" stroke="#16A34A"/>
    <text x="430" y="75" text-anchor="middle" font-size="10" font-weight="700" fill="#166534">Stage 3 Agg</text>
    <text x="430" y="92" text-anchor="middle" font-size="9" fill="#16A34A">few workers</text>
    <text x="430" y="108" text-anchor="middle" font-size="8" fill="#6B7280">final result</text>
    <text x="260" y="30" text-anchor="middle" font-size="11" font-weight="700" fill="#1F2937">Q4 knee-point configuration (paper Fig 6)</text>
  </svg>''')


def svg_comparison_matrix():
    return fig("Diagram: Feature checklist. Green = Odyssey strength. Orange = trade-off or limitation.", '''
  <svg viewBox="0 0 520 200" xmlns="http://www.w3.org/2000/svg">
    <rect width="520" height="200" fill="#FAFBFC"/>
    <text x="100" y="30" font-size="10" font-weight="700" fill="#374151">Feature</text>
    <text x="220" y="30" text-anchor="middle" font-size="10" font-weight="700" fill="#2563EB">Odyssey</text>
    <text x="320" y="30" text-anchor="middle" font-size="10" font-weight="700" fill="#D97706">Athena</text>
    <text x="420" y="30" text-anchor="middle" font-size="10" font-weight="700" fill="#6B7280">Ditto</text>
    <line x1="40" y1="38" x2="480" y2="38" stroke="#E5E7EB"/>
    <text x="40" y="58" font-size="9" fill="#374151">Auto plan search</text>
    <circle cx="220" cy="54" r="8" fill="#16A34A"/><circle cx="320" cy="54" r="8" fill="#DC2626"/><circle cx="420" cy="54" r="8" fill="#F59E0B"/>
    <text x="40" y="88" font-size="9" fill="#374151">No query profiling</text>
    <circle cx="220" cy="84" r="8" fill="#16A34A"/><circle cx="320" cy="84" r="8" fill="#16A34A"/><circle cx="420" cy="84" r="8" fill="#DC2626"/>
    <text x="40" y="118" font-size="9" fill="#374151">Pareto cost/latency menu</text>
    <circle cx="220" cy="114" r="8" fill="#16A34A"/><circle cx="320" cy="114" r="8" fill="#DC2626"/><circle cx="420" cy="114" r="8" fill="#DC2626"/>
    <text x="40" y="148" font-size="9" fill="#374151">10 TB scale</text>
    <circle cx="220" cy="144" r="8" fill="#16A34A"/><circle cx="320" cy="144" r="8" fill="#DC2626"/><circle cx="420" cy="144" r="8" fill="#F59E0B"/>
    <text x="40" y="178" font-size="9" fill="#374151">Per-stage worker sizing</text>
    <circle cx="220" cy="174" r="8" fill="#16A34A"/><circle cx="320" cy="174" r="8" fill="#9CA3AF"/><circle cx="420" cy="174" r="8" fill="#DC2626"/>
    <text x="460" y="185" font-size="8" fill="#6B7280">green=yes red=no orange=partial</text>
  </svg>''')


def svg_h5_alignment():
    return fig("Diagram: Heuristic H5 - partition alignment. 4 workers in stage 2 means stage 1 writes exactly 4 partition files.", '''
  <svg viewBox="0 0 520 160" xmlns="http://www.w3.org/2000/svg">
    <text x="130" y="25" text-anchor="middle" font-size="10" font-weight="700" fill="#374151">Stage 1 output (4 partitions)</text>
    <rect x="50" y="35" width="40" height="50" rx="4" fill="#DBEAFE" stroke="#2563EB"/>
    <rect x="100" y="35" width="40" height="50" rx="4" fill="#DBEAFE" stroke="#2563EB"/>
    <rect x="150" y="35" width="40" height="50" rx="4" fill="#DBEAFE" stroke="#2563EB"/>
    <rect x="200" y="35" width="40" height="50" rx="4" fill="#DBEAFE" stroke="#2563EB"/>
    <text x="130" y="65" text-anchor="middle" font-size="8" fill="#1E40AF">p1..p4</text>
    <path d="M260 60 H300" stroke="#16A34A" stroke-width="2" marker-end="url(#arrH)"/>
    <text x="280" y="52" text-anchor="middle" font-size="8" fill="#16A34A">w2=4</text>
    <text x="390" y="25" text-anchor="middle" font-size="10" font-weight="700" fill="#374151">Stage 2 (4 Lambdas)</text>
    <circle cx="330" cy="60" r="18" fill="#2563EB"/><circle cx="380" cy="60" r="18" fill="#2563EB"/>
    <circle cx="430" cy="60" r="18" fill="#2563EB"/><circle cx="480" cy="60" r="18" fill="#2563EB"/>
    <text x="405" y="65" text-anchor="middle" font-size="8" fill="#FFF">L1-L4</text>
    <text x="260" y="130" text-anchor="middle" font-size="9" fill="#6B7280">Mismatch (3 files, 4 workers) causes straggers - one Lambda idle, one overloaded</text>
    <defs><marker id="arrH" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#16A34A"/></marker></defs>
  </svg>''')


def svg_worker_lambda_thread():
    return fig("Diagram: Three levels of parallelism. Many workers (Lambdas) across the stage; threads inside each Lambda use multiple cores.", '''
  <svg viewBox="0 0 640 320" xmlns="http://www.w3.org/2000/svg">
    <rect width="640" height="320" fill="#FAFBFC"/>
    <text x="320" y="28" text-anchor="middle" font-size="13" font-weight="700" fill="#1F2937">Worker vs Lambda vs Thread</text>
    <rect x="40" y="48" width="560" height="72" rx="8" fill="#EFF6FF" stroke="#BFDBFE" stroke-dasharray="4 2"/>
    <text x="320" y="68" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">Query stage (e.g. scan 800 GB) — horizontal parallelism</text>
    <text x="320" y="86" text-anchor="middle" font-size="9" fill="#3B82F6">200 workers = 200 parallel units = usually 200 Lambda invocations</text>
    <rect x="70" y="98" width="100" height="14" rx="3" fill="#2563EB"/><rect x="180" y="98" width="100" height="14" rx="3" fill="#2563EB"/>
    <rect x="290" y="98" width="100" height="14" rx="3" fill="#2563EB"/><text x="410" y="108" font-size="9" fill="#6B7280">... x200</text>
    <rect x="60" y="138" width="160" height="130" rx="10" fill="#FFF" stroke="#2563EB" stroke-width="2"/>
    <text x="140" y="158" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">1 Worker = 1 Lambda</text>
    <text x="140" y="174" text-anchor="middle" font-size="8" fill="#6B7280">Processes one partition (~4 GB)</text>
    <rect x="75" y="186" width="130" height="68" rx="6" fill="#F0FDF4" stroke="#86EFAC"/>
    <text x="140" y="202" text-anchor="middle" font-size="8" font-weight="600" fill="#166534">Lambda container (4 GB RAM)</text>
    <rect x="85" y="212" width="52" height="32" rx="4" fill="#DCFCE7" stroke="#22C55E"/>
    <rect x="143" y="212" width="52" height="32" rx="4" fill="#DCFCE7" stroke="#22C55E"/>
    <text x="111" y="232" text-anchor="middle" font-size="8" fill="#15803D">Core 1</text>
    <text x="169" y="232" text-anchor="middle" font-size="8" fill="#15803D">Core 2</text>
    <text x="111" y="248" text-anchor="middle" font-size="7" fill="#166534">Thread A</text>
    <text x="169" y="248" text-anchor="middle" font-size="7" fill="#166534">Thread B</text>
    <text x="140" y="262" text-anchor="middle" font-size="7" fill="#6B7280">Vertical parallelism inside one billable unit</text>
    <rect x="250" y="138" width="330" height="130" rx="10" fill="#FFFBEB" stroke="#FDE68A"/>
    <text x="415" y="158" text-anchor="middle" font-size="10" font-weight="700" fill="#92400E">How they relate</text>
    <text x="265" y="182" font-size="9" fill="#78350F">• <tspan font-weight="600">Worker</tspan> = job slice at stage level (planner picks count)</text>
    <text x="265" y="200" font-size="9" fill="#78350F">• <tspan font-weight="600">Lambda</tspan> = AWS box that runs the worker code (pay per invoke + GB-sec)</text>
    <text x="265" y="218" font-size="9" fill="#78350F">• <tspan font-weight="600">Thread</tspan> = shared-memory helper inside one Lambda (engine detail)</text>
    <text x="265" y="242" font-size="9" fill="#78350F">• VM databases: workers often = long-lived processes on fixed nodes</text>
    <text x="265" y="258" font-size="9" fill="#78350F">• Serverless: workers spin up/down; state lives in S3, not in the worker</text>
    <path d="M220 200 L248 200" stroke="#9CA3AF" stroke-width="1.5" marker-end="url(#arrWLT)"/>
    <text x="234" y="194" text-anchor="middle" font-size="7" fill="#6B7280">zoom</text>
    <defs><marker id="arrWLT" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#9CA3AF"/></marker></defs>
  </svg>''')


def svg_datafusion_arch():
    return fig("Diagram: DataFusion query pipeline. SQL becomes logical then physical plans; TableProvider + object_store supply Parquet bytes from S3.", '''
  <svg viewBox="0 0 640 260" xmlns="http://www.w3.org/2000/svg">
    <rect width="640" height="260" fill="#FAFBFC"/>
    <text x="320" y="24" text-anchor="middle" font-size="13" font-weight="700" fill="#1F2937">Apache DataFusion architecture (simplified)</text>
    <rect x="40" y="44" width="100" height="36" rx="6" fill="#DBEAFE" stroke="#2563EB"/><text x="90" y="66" text-anchor="middle" font-size="9" font-weight="600" fill="#1E40AF">SQL / DataFrame</text>
    <path d="M140 62 H170" stroke="#6B7280" marker-end="url(#arrDF)"/>
    <rect x="170" y="44" width="110" height="36" rx="6" fill="#E0E7FF" stroke="#4F46E5"/><text x="225" y="66" text-anchor="middle" font-size="9" fill="#3730A3">LogicalPlan</text>
    <path d="M280 62 H310" stroke="#6B7280" marker-end="url(#arrDF)"/>
    <rect x="310" y="44" width="120" height="36" rx="6" fill="#EDE9FE" stroke="#7C3AED"/><text x="370" y="66" text-anchor="middle" font-size="9" fill="#5B21B6">Physical ExecutionPlan</text>
    <path d="M430 62 H460" stroke="#6B7280" marker-end="url(#arrDF)"/>
    <rect x="460" y="44" width="140" height="36" rx="6" fill="#DCFCE7" stroke="#16A34A"/><text x="530" y="66" text-anchor="middle" font-size="9" fill="#166534">Arrow RecordBatches</text>
    <rect x="80" y="110" width="480" height="56" rx="8" fill="#FFF" stroke="#D97706" stroke-width="1.5"/>
    <text x="320" y="130" text-anchor="middle" font-size="10" font-weight="700" fill="#92400E">SessionContext</text>
    <text x="320" y="148" text-anchor="middle" font-size="8" fill="#78350F">catalog + config + register_object_store(s3://) + register_table / register_parquet</text>
    <rect x="60" y="190" width="200" height="48" rx="6" fill="#FFFBEB" stroke="#FDE68A"/>
    <text x="160" y="210" text-anchor="middle" font-size="9" font-weight="600" fill="#92400E">TableProvider / ListingTable</text>
    <text x="160" y="226" text-anchor="middle" font-size="8" fill="#78350F">schema + scan() + pushdown hints</text>
    <rect x="380" y="190" width="200" height="48" rx="6" fill="#F0F9FF" stroke="#7DD3FC"/>
    <text x="480" y="210" text-anchor="middle" font-size="9" font-weight="600" fill="#0369A1">object_store crate</text>
    <text x="480" y="226" text-anchor="middle" font-size="8" fill="#0C4A6E">GET byte ranges from S3 (pull reads)</text>
    <path d="M260 214 H380" stroke="#6B7280" stroke-dasharray="4 2" marker-end="url(#arrDF)"/>
    <defs><marker id="arrDF" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#6B7280"/></marker></defs>
  </svg>''')


def svg_parquet_arrow():
    return fig("Diagram: On disk Parquet has row groups and column chunks; DataFusion decodes into in-memory Arrow columns (zero-copy friendly).", '''
  <svg viewBox="0 0 640 240" xmlns="http://www.w3.org/2000/svg">
    <text x="160" y="22" text-anchor="middle" font-size="11" font-weight="700" fill="#374151">Parquet file on S3</text>
    <rect x="30" y="34" width="260" height="170" rx="8" fill="#FFF" stroke="#D97706" stroke-width="1.5"/>
    <text x="50" y="54" font-size="8" fill="#92400E">PAR1 magic</text>
    <rect x="50" y="62" width="50" height="40" rx="3" fill="#FEF3C7" stroke="#F59E0B"/><text x="75" y="86" text-anchor="middle" font-size="7" fill="#92400E">RG1 col A</text>
    <rect x="110" y="62" width="50" height="40" rx="3" fill="#FEF3C7" stroke="#F59E0B"/><text x="135" y="86" text-anchor="middle" font-size="7" fill="#92400E">RG1 col B</text>
    <rect x="50" y="108" width="50" height="40" rx="3" fill="#FFEDD5" stroke="#FB923C"/><text x="75" y="132" text-anchor="middle" font-size="7" fill="#9A3412">RG2 col A</text>
    <rect x="110" y="108" width="50" height="40" rx="3" fill="#FFEDD5" stroke="#FB923C"/><text x="135" y="132" text-anchor="middle" font-size="7" fill="#9A3412">RG2 col B</text>
    <rect x="170" y="150" width="100" height="28" rx="3" fill="#FDE68A" stroke="#EAB308"/><text x="220" y="168" text-anchor="middle" font-size="7" fill="#713F12">Footer metadata (Thrift)</text>
    <text x="50" y="188" font-size="8" fill="#92400E">Reader starts at footer: min/max stats, offsets</text>
    <path d="M300 120 H340" stroke="#16A34A" stroke-width="2" marker-end="url(#arrPA)"/>
    <text x="320" y="112" text-anchor="middle" font-size="8" fill="#16A34A">decode</text>
    <text x="470" y="22" text-anchor="middle" font-size="11" font-weight="700" fill="#374151">Arrow in memory</text>
    <rect x="350" y="34" width="260" height="170" rx="8" fill="#FFF" stroke="#2563EB" stroke-width="1.5"/>
    <rect x="370" y="58" width="200" height="28" rx="4" fill="#DBEAFE"/><text x="470" y="76" text-anchor="middle" font-size="8" fill="#1E40AF">Column A (contiguous array)</text>
    <rect x="370" y="94" width="200" height="28" rx="4" fill="#DBEAFE"/><text x="470" y="112" text-anchor="middle" font-size="8" fill="#1E40AF">Column B (contiguous array)</text>
    <rect x="370" y="130" width="200" height="28" rx="4" fill="#DBEAFE"/><text x="470" y="148" text-anchor="middle" font-size="8" fill="#1E40AF">Column C (contiguous array)</text>
    <text x="470" y="180" text-anchor="middle" font-size="8" fill="#6B7280">RecordBatch = set of columns DataFusion operators consume</text>
    <defs><marker id="arrPA" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#16A34A"/></marker></defs>
  </svg>''')


def svg_s3_query_flow():
    return fig("Diagram: S3 Parquet query flow — register object store, register table, run SQL. Odyssey does the same pattern at Lambda scale with many workers.", '''
  <svg viewBox="0 0 640 200" xmlns="http://www.w3.org/2000/svg">
    <rect x="30" y="50" width="90" height="40" rx="20" fill="#FF9900" stroke="#EA580C"/><text x="75" y="74" text-anchor="middle" font-size="9" fill="#FFF" font-weight="600">S3 bucket</text>
    <text x="75" y="38" text-anchor="middle" font-size="8" fill="#9A3412">Parquet files</text>
    <path d="M120 70 H160" stroke="#6B7280" marker-end="url(#arrS3)"/>
    <text x="140" y="62" text-anchor="middle" font-size="7" fill="#6B7280">GET ranges</text>
    <rect x="160" y="45" width="120" height="50" rx="6" fill="#EFF6FF" stroke="#2563EB"/><text x="220" y="68" text-anchor="middle" font-size="8" font-weight="600" fill="#1E40AF">register_object_store</text><text x="220" y="82" text-anchor="middle" font-size="7" fill="#3B82F6">s3:// prefix</text>
    <path d="M280 70 H320" stroke="#6B7280" marker-end="url(#arrS3)"/>
    <rect x="320" y="45" width="120" height="50" rx="6" fill="#F0FDF4" stroke="#16A34A"/><text x="380" y="68" text-anchor="middle" font-size="8" font-weight="600" fill="#166534">register_parquet</text><text x="380" y="82" text-anchor="middle" font-size="7" fill="#15803D">table name + path</text>
    <path d="M440 70 H480" stroke="#6B7280" marker-end="url(#arrS3)"/>
    <rect x="480" y="45" width="130" height="50" rx="6" fill="#EDE9FE" stroke="#7C3AED"/><text x="545" y="68" text-anchor="middle" font-size="8" font-weight="600" fill="#5B21B6">ctx.sql("SELECT...")</text><text x="545" y="82" text-anchor="middle" font-size="7" fill="#6D28D9">predicate pushdown</text>
    <rect x="120" y="120" width="400" height="56" rx="8" fill="#FFFBEB" stroke="#FDE68A"/>
    <text x="320" y="142" text-anchor="middle" font-size="9" fill="#78350F">Odyssey link: same Parquet-on-S3 stack, but planner picks worker count/memory per stage</text>
    <text x="320" y="160" text-anchor="middle" font-size="8" fill="#92400E">DataFusion = learn the engine layer; Odyssey paper = learn the serverless planning layer on top</text>
    <defs><marker id="arrS3" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#6B7280"/></marker></defs>
  </svg>''')


def svg_object_store_ops():
    return fig("Diagram: Object store operations. DataFusion pulls data with ranged GETs; writes use PUT. Listing discovers files.", '''
  <svg viewBox="0 0 640 220" xmlns="http://www.w3.org/2000/svg">
    <text x="320" y="22" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">object_store API (S3 backend)</text>
    <rect x="40" y="40" width="160" height="70" rx="8" fill="#EFF6FF" stroke="#2563EB"/>
    <text x="120" y="62" text-anchor="middle" font-size="10" font-weight="700" fill="#1E40AF">GET (pull / read)</text>
    <text x="120" y="78" text-anchor="middle" font-size="8" fill="#3B82F6">Byte range: bytes 0-3 for PAR1 magic</text>
    <text x="120" y="92" text-anchor="middle" font-size="8" fill="#3B82F6">Tail range: last 8KB for Parquet footer</text>
    <text x="120" y="104" text-anchor="middle" font-size="8" fill="#3B82F6">Chunk range: column data only</text>
    <rect x="240" y="40" width="160" height="70" rx="8" fill="#F0FDF4" stroke="#16A34A"/>
    <text x="320" y="62" text-anchor="middle" font-size="10" font-weight="700" fill="#166534">PUT (push / write)</text>
    <text x="320" y="78" text-anchor="middle" font-size="8" fill="#15803D">Upload query output files</text>
    <text x="320" y="92" text-anchor="middle" font-size="8" fill="#15803D">Write intermediate shuffle to S3</text>
    <text x="320" y="104" text-anchor="middle" font-size="8" fill="#15803D">Odyssey stage outputs = many PUTs</text>
    <rect x="440" y="40" width="160" height="70" rx="8" fill="#FFFBEB" stroke="#F59E0B"/>
    <text x="520" y="62" text-anchor="middle" font-size="10" font-weight="700" fill="#92400E">LIST (discover)</text>
    <text x="520" y="78" text-anchor="middle" font-size="8" fill="#78350F">Find all .parquet under prefix</text>
    <text x="520" y="92" text-anchor="middle" font-size="8" fill="#78350F">Expensive at huge directories</text>
    <text x="520" y="104" text-anchor="middle" font-size="8" fill="#78350F">DataFusion can cache LIST results</text>
    <rect x="80" y="130" width="480" height="70" rx="8" fill="#FFF" stroke="#9CA3AF"/>
    <text x="320" y="152" text-anchor="middle" font-size="9" fill="#374151">No FUSE mount — every read is an explicit HTTP request to S3</text>
    <text x="320" y="170" text-anchor="middle" font-size="8" fill="#6B7280">register_object_store("s3://", AmazonS3(...)) wires URL prefix → implementation</text>
    <text x="320" y="186" text-anchor="middle" font-size="8" fill="#DC2626">Odyssey models S3 latency + throttling because these GETs dominate serverless cost</text>
  </svg>''')


def svg_parquet_footer_detail():
    return fig("Diagram: Parquet on-disk layout. Footer-first read is why remote S3 queries can still be fast.", '''
  <svg viewBox="0 0 640 300" xmlns="http://www.w3.org/2000/svg">
    <text x="320" y="20" text-anchor="middle" font-size="12" font-weight="700" fill="#374151">Parquet file byte layout</text>
    <rect x="40" y="36" width="560" height="32" rx="4" fill="#FEF3C7" stroke="#F59E0B"/><text x="320" y="56" text-anchor="middle" font-size="9" fill="#92400E">PAR1 magic (4 bytes)</text>
    <rect x="40" y="76" width="560" height="80" rx="4" fill="#FFF" stroke="#D97706"/>
    <text x="60" y="96" font-size="9" font-weight="600" fill="#92400E">Row Group 1</text>
    <rect x="60" y="104" width="70" height="40" rx="3" fill="#FDE68A"/><text x="95" y="128" text-anchor="middle" font-size="7">col A chunk</text>
    <rect x="140" y="104" width="70" height="40" rx="3" fill="#FDE68A"/><text x="175" y="128" text-anchor="middle" font-size="7">col B chunk</text>
    <rect x="220" y="104" width="70" height="40" rx="3" fill="#FDE68A"/><text x="255" y="128" text-anchor="middle" font-size="7">col C chunk</text>
    <text x="60" y="168" font-size="8" fill="#78350F">Each chunk = pages (dictionary + data), compressed (GZIP in Odyssey eval)</text>
    <rect x="40" y="164" width="560" height="50" rx="4" fill="#FFFBEB" stroke="#FB923C"/>
    <text x="60" y="184" font-size="9" font-weight="600" fill="#9A3412">Row Group 2 ...</text>
    <rect x="40" y="222" width="400" height="36" rx="4" fill="#FDE047" stroke="#CA8A04"/><text x="240" y="244" text-anchor="middle" font-size="9" fill="#713F12">FileMetadata (Thrift): schema, row group offsets, column statistics</text>
    <rect x="450" y="222" width="80" height="36" rx="4" fill="#FEF08A"/><text x="490" y="244" text-anchor="middle" font-size="8" fill="#854D0E">metadata len</text>
    <rect x="540" y="222" width="60" height="36" rx="4" fill="#FEF3C7"/><text x="570" y="244" text-anchor="middle" font-size="8" fill="#92400E">PAR1</text>
    <path d="M520 270 L520 258" stroke="#16A34A" stroke-width="2" marker-end="url(#arrPF)"/>
    <text x="530" y="278" font-size="8" fill="#16A34A">read footer FIRST</text>
    <defs><marker id="arrPF" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#16A34A"/></marker></defs>
  </svg>''')


def svg_sql_query_timeline():
    return fig("Diagram: What happens when you run one SQL query in DataFusion (step by step).", '''
  <svg viewBox="0 0 640 340" xmlns="http://www.w3.org/2000/svg">
    <text x="320" y="20" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">One SQL query end-to-end</text>
    <rect x="30" y="34" width="580" height="28" rx="4" fill="#DBEAFE"/><text x="50" y="52" font-size="8" fill="#1E40AF">1. ctx.sql("SELECT ... FROM lineitem WHERE ...")</text>
    <rect x="30" y="68" width="580" height="28" rx="4" fill="#E0E7FF"/><text x="50" y="86" font-size="8" fill="#3730A3">2. SQL parser (sqlparser-rs) → LogicalPlan: Scan → Filter → Aggregate</text>
    <rect x="30" y="102" width="580" height="28" rx="4" fill="#EDE9FE"/><text x="50" y="120" font-size="8" fill="#5B21B6">3. Optimizer: push filter into scan, prune columns (projection pushdown)</text>
    <rect x="30" y="136" width="580" height="28" rx="4" fill="#F3E8FF"/><text x="50" y="154" font-size="8" fill="#6B21A8">4. Physical planner: ParquetExec + FilterExec + AggregateExec tree</text>
    <rect x="30" y="170" width="580" height="28" rx="4" fill="#FFEDD5"/><text x="50" y="188" font-size="8" fill="#9A3412">5. LIST s3://bucket/tpch/lineitem/ → discover .parquet files</text>
    <rect x="30" y="204" width="580" height="28" rx="4" fill="#FEF3C7"/><text x="50" y="222" font-size="8" fill="#92400E">6. GET footer metadata per file → read min/max stats per row group</text>
    <rect x="30" y="238" width="580" height="28" rx="4" fill="#DCFCE7"/><text x="50" y="256" font-size="8" fill="#166534">7. GET only needed column chunks → decompress GZIP → Arrow RecordBatch</text>
    <rect x="30" y="272" width="580" height="28" rx="4" fill="#BBF7D0"/><text x="50" y="290" font-size="8" fill="#15803D">8. Run filter/join/agg kernels on Arrow columns → stream results to client</text>
    <rect x="30" y="306" width="580" height="24" rx="4" fill="#FEE2E2"/><text x="50" y="322" font-size="8" fill="#991B1B">Odyssey adds: pick how many parallel Lambdas do steps 5-8 per stage + shuffle between stages</text>
  </svg>''')


def svg_datafusion_odyssey_stack():
    return fig("Diagram: Two-layer stack. DataFusion = engine inside one process. Odyssey = planner + many Lambdas around that engine pattern.", '''
  <svg viewBox="0 0 640 280" xmlns="http://www.w3.org/2000/svg">
    <text x="320" y="22" text-anchor="middle" font-size="12" font-weight="700" fill="#1F2937">Where DataFusion ends and Odyssey begins</text>
    <rect x="40" y="40" width="560" height="90" rx="10" fill="#EDE9FE" stroke="#7C3AED" stroke-width="2"/>
    <text x="320" y="62" text-anchor="middle" font-size="11" font-weight="700" fill="#5B21B6">ODYSSEY LAYER (paper focus)</text>
    <text x="320" y="80" text-anchor="middle" font-size="9" fill="#6D28D9">SL Planner: Pareto search over worker count, memory, partitions, S3 storage class</text>
    <text x="320" y="96" text-anchor="middle" font-size="9" fill="#6D28D9">Cost model: cold starts, S3 throttle, Lambda invoke limits</text>
    <text x="320" y="112" text-anchor="middle" font-size="9" fill="#6D28D9">Deploy: user picks knee point on cost/latency curve</text>
    <rect x="40" y="150" width="560" height="110" rx="10" fill="#DBEAFE" stroke="#2563EB" stroke-width="2"/>
    <text x="320" y="172" text-anchor="middle" font-size="11" font-weight="700" fill="#1E40AF">DATAFUSION / ENGINE LAYER (professor prep)</text>
    <text x="320" y="190" text-anchor="middle" font-size="9" fill="#1D4ED8">SQL → LogicalPlan → ExecutionPlan</text>
    <text x="320" y="206" text-anchor="middle" font-size="9" fill="#1D4ED8">TableProvider + object_store + Parquet → Arrow</text>
    <text x="320" y="222" text-anchor="middle" font-size="9" fill="#1D4ED8">Scan / Join / Aggregate operators, predicate pushdown</text>
    <text x="320" y="246" text-anchor="middle" font-size="9" fill="#1D4ED8">Odyssey SL engine uses same operator types; DataFusion teaches the vocabulary</text>
    <rect x="40" y="268" width="560" height="0" fill="none"/>
    <text x="320" y="268" text-anchor="middle" font-size="8" fill="#6B7280">S3 Parquet files (TPC-H) — shared storage layer both systems read</text>
  </svg>''')


def all_diagram_css():
    return """
    .diagram-wrap { margin: 24px 0; border: 1px solid #E5E7EB; border-radius: 12px; overflow: hidden; background: #FAFBFC; }
    .diagram-wrap figcaption { font-size: calc(13px * var(--font-scale)); color: #374151; padding: 12px 16px; background: #F9FAFB; border-bottom: 1px solid #E5E7EB; font-weight: 500; line-height: 1.5; }
    .diagram-wrap svg { width: 100%; display: block; min-height: 120px; }
    .diagram-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 24px 0; }
    .diagram-grid .diagram-wrap { margin: 0; }
    @media (max-width: 768px) { .diagram-grid { grid-template-columns: 1fr; } }
    """
