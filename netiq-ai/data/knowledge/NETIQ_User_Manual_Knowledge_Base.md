# 1 Introduction

This manual is a guided, screen-by-screen guide to the NETIQ web application. It follows the order in which you actually use the tool - sign in, learn the work space, search, read the dashboards, see the whole network, audit it, browse the inventory, and let AI fill the gaps - and documents every screen in its proper section.

## 1.1 About This Manual

This manual is a guided, screen-by-screen guide to the NETIQ web application. It follows the order in which you actually use the tool - sign in, learn the work space, search, read the dashboards, see the whole network, audit it, browse the inventory, and let AI fill the gaps - and documents every screen in its proper module section.

### 1.1.1 Purpose & Scope

To let a brand-new user understand and operate NETIQ independently, across the live domains: RAN, Microwave (MW), UBR, Transport, FTTH, Wireline and end-to-end service stitching from RAN to Core. Core, IP/Router and Fibre are roadmap domains, noted where the user interface already exposes them.

### 1.1.2 Intended Audience

|**Audience**|**How they use NETIQ**|
|---|---|
|**End Users**|View dashboards, inventory and reports; export data.|
|**Operations Team**|Monitor health, validate inventory, action daily checks.|
|**NOC Team**|Watch health gauges and anomaly insights; triage.|
|**Audit Team**|Run and interpret audits, track compliance.|
|**Administrators**|Manage users, roles, schedulers, rules and access.|
|**Planning & Analytics**|Use baselines, AI inference and trend analysis.|

### 1.1.3 How to Read This Manual

- **Navigation boxes** show the exact click-path to reach each screen in the tool.

- **Descriptions** explain what a screen is for and what it shows.

- **Key-element tables** list the controls and data on screen, with whether each is mandatory.

- **How-to steps** give the steps to operate the screen and the result you should expect.

- **"In practice" notes** show a realistic example of who uses the screen and why.

**Note: Each tool screen is documented once, in the module section where you use it. Section 22 (Appendix) carries a Navigation Quick Reference that indexes every figure by its click-path. Companion documents (this release): NETIQ Solution Document v3.3 (design reference, including §9.10 AI-driven service stitching and §18.5 AI Intelligence dashboards) and NETIQ Technical Solution Document v1.2 (build-level design, §5.6§5.8). Section 5.5 maps every report in this manual to its design section. Related document: This manual is the operating companion to the NETIQ Solution Document (RAN & Microwave Audit & Intelligence Platform). The Solution Document is the controlling design reference and carries the objective, problem statement, stakeholders, solution and data architecture, the Functional Requirement Document (FRD), reporting schema, KPIs and acceptance criteria, test cases and non-functional requirements. For the design, requirement or test-level detail behind any screen described here, refer to the Solution Document.**

## 1.2 System Overview

Before the how, the why. A modern telecom operator does not run one network; it runs dozens of overlapping ones. Radio runs on 2G, 4G and 5G. Those sites are carried by microwave, ultrabroadband radio, fibre and wireline transport, then handed up through aggregation and IP into the core. Each technology comes from a different vendor, and each vendor's element manager knows only its own corner of the world.

The result is familiar to anyone in a NOC: ask how many 5G cells are live in a circle and three systems give three answers, none agreeing with the planning sheet. Sites appear under two names; decommissioned hardware lingers in one inventory and has vanished from another. Reconciling this by hand is slow, error-prone and never finished.

### 1.2.1 What NETIQ Does About It

**NETIQ - Network Intelligence & Quality -** collects the configuration-management (CM) dumps from every domain, normalises each vendor's dialect into one common model, audits the result against rules that encode what good data looks like, and stitches the pieces into a single end-toend picture from a radio cell to the core. It does not replace the systems you run; it sits above them and reconciles them, so every team can ask one place and trust the answer.

### 1.2.2 A Day in the Life

- **The NOC engineer** opens the dashboard at handover, confirms today's dumps processed, and triages the loudest anomalies before stand-up.

- **The operations analyst** validates thousands of nodes for their circle in an hour, not a week.

- **The auditor** works high-severity findings first, fixes at source, and watches them clear next cycle.

- **The planner** compares circles and vendors and plans capacity on a baseline they can defend.

- **The manager** watches the stitch percentage climb and reports service readiness with evidence.

### 1.2.3 Business Outcomes

|**Before NETIQ**|**With NETIQ**|
|---|---|
|**Several conflicting inventories per domain.**|One reconciled, audited inventory across all domains.|

|**Before NETIQ**|**With NETIQ**|
|---|---|
|**Manual, periodic, stale reconciliation.**|Automated reconciliation on every cycle.|
|**Issues found late, by accident.**|Issues surfaced continuously as audit findings.|
|**No end-to-end view of a service.**|RAN-to-Core stitching with a stitch-quality score.|
|**Each team in its own tool.**|Every team in one role-aware console.|

## 1.3 Key Features

- **Multi-vendor data collection** - scheduled collection of configuration-management (CM) dumps from every domain’s NMS / EMS (RAN vendors Ericsson, Nokia, Huawei, Samsung and ZTE; microwave / UBR OEMs such as Ceragon and Cambium).

- **Normalisation into one common model** - vendor-specific dialects are reconciled into a single node / cell / hardware / link / IP data model.

- **Automated auditing** - Validation, Duplicate and Mapping / Compliance checks run every cycle through the Network Health Scorecard.

- **End-to-end service stitching** - RAN-to-Core topology with a stitch-quality score, visualised on the Service Path Explorer canvas.

- **Explain able AI inference** - the AI Insights Engine fills gaps the raw data leaves, each inference carrying a stated confidence score.

- **Single source of truth** - the Network Truth Repository holds the normalised, audited inventory across RAN, Transport, FTTH and Wireline.

- **Real-time operational dashboards** - the Network Intelligence View for Radio, Transport, Microwave and UBR.

- **Catchy Search command palette and a guided Platform Tour** for fast navigation and onboarding.

- **Full decommission audit trail** - the Decommission Ledger records every retired, deleted or decommissioned asset.

- **Role-based access control, one-click exports and notifications** across every screen.

- **AI Intelligence (BETA) dashboards** - eight AI/ML audit dashboards (degraded links, frequency deviation, missing-parameter prediction, duplicate resolution, baseline deviation, Cell-to-RU suggestion, 5G upgrade readiness and GPS suggestion) under the Network Intelligence View.

- **AI-driven service stitching** - every RAN service traced RAN → MW / UBR / FTTH → L2 Access POP → AGW → Core, scored 0-100 (Stitched, Partial, Suggested, Unresolved) with an AI audit that proposes missing links.

- **Smart Filter (AI) and change tracking** - context-aware plain-language prompts on dashboards and on the stitching canvas, and per-node-type Technology / ID / Name change tracking between cycles.

# 2 Getting Started

Every session begins at the sign-in screen. There is nothing to install locally - the browser is simply the window onto the server. On success the platform scopes everything you see to the circles and domains your role permits.

## 2.1 System Requirements

NETIQ is a fully browser-based platform, so there is no desktop client or plug-in to install on your machine. You reach it over your corporate network using a standard web browser. The table below lists the recommended environment for the best experience.

|**Item**|**Recommendation**|
|---|---|
|**Web browser**|Latest version of Google Chrome, Microsoft Edge or Mozilla Firefox. Internet Explorer is not supported.|
|**Screen resolution**|1366 x 768 minimum; 1920 x 1080 (Full HD) or higher is recommended for the dashboards and the Service Path Explorer canvas.|
|**Network access**|HTTPS connectivity to the NETIQ application URL provided by your administrator, over the corporate LAN or VPN.|
|**Account**|A valid NETIQ user account with a role assigned by your administrator (see User Roles & Access Control).|
|**Hardware**|Any current desktop or laptop able to run the supported browsers; 8 GB RAM or more is comfortable for the larger inventory grids.|

If a dashboard does not render correctly, check your browser and resolution against this list first (see also Troubleshooting Guide, Browser Issues).

## 2.2 Accessing the System

**Step 1:** Open your web browser.

**Step 2:** Navigate to: [System URL]

**Step 3:** You will see the login screen.

## 2.3 The Login Screen

**Navigation:** Open a browser and navigate to the NETIQ application URL, for example http://<server-ip>:8095/login.

*Figure 1 - NetIQ NMS sign-in screen*

The login page is split into a product banner on the left and the NetIQ NMS sign-in card on the right. The banner introduces the platform as "Intelligent Network Monitoring" and highlights its three pillars - lightning-fast anomaly detection, precision network analytics and predictive performance optimisation. The card authenticates the user and establishes a role-based session that governs which circles, domains and actions are available for the rest of the session.

#### 2.3.1 Key elements on this screen

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**Username**|Registered user e-mail / login ID.|Yes|For example admin@netiq.com.|
|**Password**|Account password.|Yes|Masked; obeys the password policy.|
|**Sign In**|Submits the credentials and starts the session.|Yes|Button with arrow.|
|**System Online indicator**|Shows that the platform back- end is reachable.|No|Green status badge, lower-left.|
|**Secure / Real- time / Connected badges**|Decorative trust indicators.|No|Informational only.|

## 2.3.2 How to sign in

   1. Enter the registered Username (e-mail).

   2. Enter the Password.

3. Click Sign In.

4. On success the default dashboard loads; on failure an inline error is shown - re-enter the credentials or use your organisation's password-reset process.

**Result: An authenticated session and redirection to the default dashboard, with menu items and data filtered to your role and circle scope. In practice. A Circle Operations engineer starts the day by signing in; the session immediately restricts visibility to that engineer's circle, ensuring data governance from the first click.**

### 2.3.3 Forgot Password & Account Recovery

If you cannot sign in because you have forgotten your password, avoid repeated attempts — repeated failures may lock the account. Instead:

**Use the password-reset option.** If your deployment uses NETIQ's built-in login, select the Forgot Password link on the login screen and follow the e-mailed reset instructions.

**Single sign-on accounts.** If your organisation signs in to NETIQ through corporate single signon (SSO/LDAP), your NETIQ password is your network account password — reset it through your normal corporate process, not in NETIQ.

**Still locked out?** Contact your NETIQ administrator, or the support desk listed in Support & Contact Information, to have the account unlocked or the password reset.

## 2.4 First Time Setup

The first time you sign in to NETIQ there is no lengthy installation — the goal is simply to get oriented. Once you have logged in we recommend the following:

**Confirm your profile and role.** Open the profile menu (top-right) and check that your name, e- mail and assigned role/circle are correct (see User Profile & Settings). Raise anything wrong with your administrator.

**Set your defaults.** If your deployment allows it, set your default landing dashboard, time zone and notification preferences so the work space opens the way you want.

**Take the Platform Tour.** Launch the guided Platform Tour for a step-by-step walk through of the dashboards, inventory grids, scorecard and Service Path Explorer.

**Bookmark what you use.** Note the dashboards and reports relevant to your role so you can return to them quickly through the sidebar or Catchy Search.

# 3 User Interface Overview

Once you sign in, every screen in NETIQ shares the same frame: a left application sidebar that groups the platform into six sections, and a top command bar that scopes and searches whatever you are looking at. Learning this frame once means every later screen is easy to read.

## 3.1 The Application Sidebar

The sidebar is your launchpad. It groups everything into collapsible sections; expand any section to jump straight to that part of the tool. The six sections, top to bottom, are:

- **Network Intelligence View -** the real-time operational dashboards for Radio, Transport, Microwave and UBR. This is the landing area after login.

- **Service Path Explorer Canvas -** the end-to-end topology and stitching work space, branded inside the tool as "NetIQ Stitching - NOC Operations Platform".

- **Network Health Scorecard -** the audit module: a tree of data-quality validators organised into Validation, Duplicate and Mapping families for RAN and Transport.

- **Network Truth Repository -** the normalised inventory databases - the single source of truth for nodes, cells, hardware, ports, links and IP across RAN, Transport, FTTH and Wireline.

- **AI Insights Engine -** explain able AI inference reports for sites, nodes and cells, each with a confidence score.

- **Decommission Ledger -** a fully audi table log of retired, deleted and decommissioned assets across RAN and Transport.

In the current build the **Network Intelligence View** section expands into five entries: **AI Intelligence (BETA)** - the AI/ML audit dashboards (Section 4.1.6) - followed by **Radio Intelligence** , **Transport Intelligence** , **Microwave Intelligence** and **UBR Intelligence** . A status tile at the foot of the sidebar reports platform health (for example "All systems operational - Last updated: 2 mins ago").

*Figure 62 - NETIQ Intelligence sidebar, collapsed (left) and with Network Intelligence View*

#### expanded (right)

*Figure 63 - NETIQ landing page: sidebar, AI search bar, RAN / Txn hub, discovery KPI strip, NMS health, Audit Insights and AI Inference Tip:* A collapse toggle sits at the top-left of the command bar. Collapse the sidebar to give a wide report more horizontal room, then expand it again to navigate.

## 3.2 The Top Command Bar

The command bar runs across the top of every screen. From left to right it carries the sidebar toggle, the Catchy Search box, and a set of context controls that scope the whole view.

|**Element / Field Sidebar toggle**|**Description** Collapses or expands the left navigation.|**Mandatory** No|**Remarks** Icon, far left.|
|---|---|---|---|
|**Catchy Search box**|Opens the command palette to find sites, run checks or jump to a screen.|No|See Section 3.5.|
|**Project Hub switcher (RAN / Txn)**|Switches the whole work space between the Radio Access Network (RAN) context and the Transmission (Txn) context covering microwave, UBR and fibre backhaul.|Yes|Two-state toggle.|
|**Type dropdown**|In Txn mode, selects the transmission layer to analyse: ALL, MW or UBR. In RAN mode it reads RAN.|Yes|Re-scopes dashboards and reports.|
|**Circle dropdown**|Scopes the view to ALL circles or one specific circle, within your RBAC assignment.|Yes|Sticky for the session.|
|**Fullscreen / expand**|Expands the work space to fill the browser window.|No|Icon.|
|**Theme / settings**|Adjusts the appearance of the console.|No|Icon.|
|**Profile avatar**|Account menu (profile, sign-out).|No|Circular "A" avatar, far right.|
|**Note: The Project Hub switcher is the single most important control on the bar. RAN focuses on sites, nodes and cells; Txn opens the microwave, UBR and backhaul dashboards for link status, capacity planning and planned- versus-configured analysis. The Type dropdown only appears alongside Txn.**||||

## 3.3 Controls Common to Every Report

Every inventory and audit report shares the same toolbar and grid behaviour. Learn these once and they work everywhere.

|**Element / Field View toggle**|**Description** Switches the data between table, card and list layouts.|**Mandatory** No|**Remarks** Three small icons.|
|---|---|---|---|
|**Columns**|Shows or hides individual columns so you focus on the attributes you need and remove clutter.|No|Column-visibility menu.|
|**Filters**|Filters the grid column by column - by Node ID, Cell ID, Site ID and many more parameters - to find specific records in seconds.|No|Opens a filter panel.|
||Exports the current, filtered |||
|**Export**|view to CSV or Excel. Every export mirrors exactly what is on screen.|No|Honours active filters.|
|**Advanced**|Opens an advanced query builder for complex, multi- condition searches.|No|Dropdown.|
||Click any header to sort|||
|**Column sort**|ascending or descending; combine columns for multi- level sorting.|No|Up / down arrows on headers.|
||The eye / expand icon on any row reveals the full record -|||
|**Row expand**|associations, status, last-seen / sync time and configuration - without leaving the table.|No|Per-row icon.|
|**Record count**|Shows the total number of records in the current view.|No|Footer.|
|**Pagination & rows**|Moves between pages and sets rows per page for very large tables.|No|Footer.|
|**Last-updated indicator**|Shows how long ago the data was refreshed (for example "0s ago").|No|Footer, far right.|
|**Tip: Filters chosen on the command bar (Circle,**||||

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**Vendor) are sticky for the session and carry between reports until you Reset All. Column-level filters apply to the single report you are viewing.**||||

## 3.4 The Dashboard Filter Panel

On any dashboard, a floating filter button (a blue funnel, upper-right of the metric area) slides open a panel that scopes the entire dashboard to exactly the part of the network you care about.

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**Circle**|Restricts every metric to one administrative circle.|No|Dropdown.|
|**Vendor**|Restricts to one OEM. The list shows only the vendors valid for the current domain.|No|Dropdown.|
|**Apply Filters**|Applies the selection; the whole view updates instantly.|Yes|Button.|
|**Reset**|Clears the current selection back to ALL.|No|Button.|
|**Applied Filters chips**|Show the active Circle, Domain and Vendor selections at a glance.|No|Chips.|
|**Reset All / Close**|Clears every filter or closes the panel.|No|Footer buttons.|
|**In practice. A planner opens the filter panel, sets Circle to their region and Vendor to a single OEM, and the entire dashboard - KPI strip, health gauge, audit insights and distribution charts - re-aggregates to**||||

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**that slice in one**||||
|**click.**||||

## 3.5 Catchy Search — The Command Palette

Catchy Search is the fastest way to get anywhere in NETIQ. It is more than a search box: it is a command palette that understands plain-language questions, offers one-click checks for the most common data-quality problems, and jumps straight to the matching report with its connections highlighted.

### 3.5.1 Opening Search

**Navigation:** Click the search box in the centre of the top command bar (it carries an AI spark icon and cycles through prompt suggestions such as "Show sites missing GPS coordinates").

*Figure 2 - Catchy Search / Smart Filter (BETA) palette with Quick Ideas and Smart Shortcuts*

Clicking the box opens the palette. At the top is a single input - "Ask NETIQ, search network sites or type a command..." - with an AI action button. Below it are two helper areas: a set of plain-language Quick Ideas, and a row of Smart Shortcuts.

The search box carries an AI spark icon and rotates through suggested prompts such as "Find duplicate Node IDs in network", "Search network resources..." or, on the stitching canvas, "Verify E2E service pipeline path...". In the current build the palette is labelled **Smart Filter (BETA) - Powered by AI** .

#### Figure 64 - AI search bar on the top command bar (AI spark icon with rotating prompt)

### 3.5.2 Quick Ideas (Plain-Language Prompts)

Quick Ideas are friendly, plain-English aliases for technical checks. Each one runs a precise audit behind a memorable phrase, so you do not have to remember the formal report name:

|**Quick idea (what you click)**|**What NETIQ actually finds**|
|---|---|
|**This link is feeling weak**|Microwave / backhaul links that are down or running on a single path.|
|**Lost? multiple sites forgot where they are**|Sites with missing or invalid GPS coordinates.|
|**Two nodes, same name. Confusing, right?**|Duplicate node identities discovered more than once.|
|**Your plan and reality disagree**|Links where the planned design and the live configuration do not match.|
|**These cells forgot their frequency**|Cells missing EARFCN / frequency attributes.|
|**A node that won't leave**|Ghost / legacy nodes lingering in the inventory.|
|**Unplugged? Cells without a radio unit**|Cells that are not mapped to any radio unit.|
|**This name doesn't follow the rules**|Site identifiers that breach the naming standard.|

### 3.5.3 Smart Shortcuts

Smart Shortcuts are one-click tiles for the checks operations teams run most often. The five tiles are:

   - **Critical anomalies impacting 10+ sites -** the highest-impact findings, ranked by how many sites they touch.

   - **Show sites missing GPS coordinates -** opens the GPS Accuracy Audit pre-filtered to failures.

   - **Find duplicate Node IDs in network -** opens the Duplicate Node Audit.

   - **List cells missing EARFCN -** opens the cell validation view for missing frequency attributes.

   - **Show ghost or legacy nodes -** opens the Ghost Nodes report.

## 3.5.4 How Results Open

   1. Click a Quick Idea or Smart Shortcut, or type your own query and run it.

   2. NETIQ navigates directly to the matching audit or inventory report, already filtered to the relevant records.

3. Work the result with the standard report controls - sort, filter, expand a row, or export.

**Result: A pre-filtered report open at exactly the records you asked about - for example clicking "Show sites missing GPS coordinates" lands you on the GPS Accuracy Audit showing only the failing sites. In practice. At handover, a NOC engineer opens Catchy Search, clicks "Critical anomalies impacting 10+ sites", and is taken straight to the ranked list - no menu hunting, no remembering which audit tab to open.**

### 3.5.5 Smart Filter on the Service Path Explorer

**Navigation:** Left sidebar - Service Path Explorer Canvas - click the search box in the top bar of the canvas.

On the stitching canvas the same Smart Filter switches to stitching-aware Quick Ideas and Smart Shortcuts, so stitching gaps can be opened in one click.

*Figure 65 - Smart Filter on the Service Path Explorer: stitching Quick Ideas and Smart Shortcuts*

|**Quick idea / shortcut**|**What NETIQ opens**|
|---|---|
|**Where is the edge VLAN mismatch?**|Services whose VLAN does not carry through the MW / Wireline hop (VLAN_MISMATCH / MISSING_TX_HOP).|
|**Edge routing discrepancy on L2/L3 hops**|Services where the L2 Access POP or AGW (L3) could not be confirmed (MISSING_AGW, Default_AP / Default_AGW).|
|**Inspect E2E service pipeline flow**|The animated service path for the selected service (Section 4.2.6).|

|**Quick idea / shortcut**|**What NETIQ opens**|
|---|---|
|**Stitching paths with confidence < 80%**|Services in Partial, Suggested or Unresolved state (score below 80).|
|**AI Inference: recommended topology fixes**|AI-suggested links from the stitching AI audit (Conditions 1-4) with remark and confidence.|
|**Unassigned service node identifiers**|Services without a resolved node identity on one or more hops.|
|**E2E service orchestration mix**|Distribution of services by parent media and stitch state.|
|**Sync live stitching NOC ledger / RAN ↔ Transport NOC ledger**|The stitching report (Report tab) for NOC reconciliation of RAN and transport hops.|
|**Partially stitched paths (VLAN mismatch)**|Partial services caused by VLAN gaps.|
|**Unresolved edges (missing transport nodes)**|Services with no transmission node found (NO_TX_NODE).|
|**Fully stitched active paths (E2E verified)**|Services in Stitched state (score ≥ 80).|
|**E2E service pipeline flow diagrams**|Animated topology view of stitched services.|

## 3.6 Platform Tour — The Guided Walkthrough

NETIQ ships with a built-in, interactive Platform Tour: a step-by-step walk through that highlights each control in turn and explains what it does, directly inside the live application. It is the quickest way for a new user to orient themselves.

### 3.6.1 Starting the Tour

**Navigation:** Click the Platform Tour button at the very bottom of the left sidebar.

The tour opens with a welcome card - "Welcome to NETIQ Platform" - and then walks forward one highlighted element at a time, dimming the rest of the screen so your attention stays on the control being explained.

#### Platform Tour, Step 1 of 63 - the welcome card over the Radio dashboard

The opening card sets out what the platform is, in the tool's own words: _"Welcome to NETIQ - your single, trusted source of multi-vendor network inventory. NETIQ automatically discovers, normalises and continuously audits your RAN, Microwave, UBR, FTTH and Wireline networks, then enriches everything with explain able AI. This quick tour walks you through the dashboards, reports, audits, topology and AI insights waiting for you."_

### 3.6.2 Tour Controls

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**Next / Back**|Move forward or backward through the steps.|Yes|Buttons on each card.|
|**Auto Play**|Advances the steps automatically, hands-free.|No|Toggle on each card.|
|**Skip**|Exits the tour at any point.|No|Link on each card.|
|**Step counter**|Shows progress (for example "Step 12 of 63").|No|Top of each card.|
|**Finish**|Closes the tour on the final step.|No|Button.|

### 3.6.3 The Complete Walkthrough, Step by Step

The tour runs through the whole product in journey order - 63 steps in all. The walk through below reproduces every step, grouped by area, with the explanation the tool itself shows on each step and the exact place each screen or control lives, so you can follow along in the application or use it as a reference afterwards.

#### 3.6.3.1 Orientation & Navigation (Steps 1-8)

The tour begins by naming the work space and mapping the six sidebar sections you will use for everything that follows.

**Platform Tour, Step 2 - App Sidebar Navigation: the six sidebar sections explained**

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**1**|Welcome to NETIQ - your single, trusted source of multi-vendor network inventory. It discovers, normalises and continuously audits RAN, Microwave, UBR, FTTH and Wireline, then enriches everything with explain able AI.|Sidebar - Platform Tour (opens here)|
|**2**|Your launchpad. The sidebar groups everything into collapsible sections - Network Intelligence (dashboards), Service Path Explorer (topology), Health Scorecards (audits), Truth Repositories (inventory), AI Insights and the Decommission Ledger.|Left sidebar|
|**3**|The Network Intelligence View - the real-time pulse of the network, with live discovery counts, health and anomalies for every domain, refreshed each cycle.|Sidebar - Network Intelligence View|
|**4**|The Service Path Explorer Canvas - where sites, nodes and links are stitched into complete service paths from access to core.|Sidebar - Service Path Explorer Canvas|

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**5**|The Network Health Scorecard - every data-quality check organised into a clear tree of validation, duplicate and mapping families.|Sidebar - Network Health Scorecard|
|**6**|The Network Truth Repository - the normalised inventory database sheets for nodes, cells, hardware, ports, links and IP across every domain.|Sidebar - Network Truth Repository|
|**7**|The AI Insights Engine - explain able AI that infers missing relationships and attributes from your own data, each with a confidence score.|Sidebar - AI Insights Engine|
|**8**|The Decommission Ledger - a complete, audi table log of retired, deleted and decommissioned assets across RAN and Transport.|Sidebar - Decommission Ledger|

#### 3.6.3.2 Reading the Radio (RAN) Dashboard (Steps 9-20)

Next the tour walks the RAN dashboard, control by control, from the context switcher at the top down to the distribution charts.

**Platform Tour, Step 9 - the RAN / Txn Project Hub switcher Platform Tour, Step 13 - the Health Overview card**

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**9**|Switch context in a single click. RAN focuses on the radio access network - sites, nodes and cells. Txn (Transmission) covers microwave, UBR and fibre backhaul, opening the MW dashboards for link status, capacity planning and planned-vs-configured analysis.|Top command bar - RAN / Txn toggle|
|**10**|The discovered-inventory cards summarise everything found - NMS, sites, nodes, cells and hardware. Click any card to open its counts and the detailed reports behind it.|RAN dashboard - top KPI strip|
|**11**|A floating filter that scopes the whole dashboard to a circle and / or vendor.|RAN dashboard - funnel icon (upper right)|
|**12**|Choose a circle and a vendor and apply; the entire view re-aggregates to that slice instantly.|Filter panel - Circle / Vendor - Apply|
|**13**|An at-a-glance read of your inventory's data health. Clear colour bands make the status obvious - green for clean, amber for records needing attention and red for critical issues - so you instantly know where to focus first.|RAN dashboard - Health Overview card|
|**14**|A snapshot of configuration hygiene: the top data- validation anomalies with live counts, ordered by impact, with a link to the full audit.|RAN dashboard - Audit Insights panel|

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**15**|Where NETIQ has intelligently inferred sites, nodes and cells, with totals, correct counts and a confidence breakdown.|RAN dashboard - AI Inference panel|
|**16**|A current-versus-consistent view of data quality drawn as a bar chart; click any bar to drill into the offending records.|RAN dashboard - Network Audit Overview|
|**17**|The IP-layer view of your inventory: discovered IP addresses, subnet utilisation and addressing health across the User, Control and Management planes. Essential for spotting conflicts and exhaustion risk.|RAN dashboard - Network IP Audit|
|**18**|A donut breaking the estate down by node type, with counts and percentages, so you can see your technology concentration.|RAN dashboard - Node Distribution|
|**19**|A bar chart of cells by generation and duplex type (2G / 4G / 5G, FDD / TDD / GSM) for coverage and capacity assessment.|RAN dashboard - Cell Distribution|
|**20**|Clicking a KPI opens an inline metrics panel with Total, New, Updated and Deleted counts and the change since the last cycle.|RAN dashboard - click any KPI card|

#### 3.6.3.3 The Transmission Dashboard (Steps 21-24)

Switching to Txn, the tour shows how to analyse the microwave, UBR and backhaul layers.

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**21**|In Txn mode, choose the transmission layer to analyse - ALL, MW or UBR - and the whole dashboard re-scopes to it.|Top bar (Txn) - Type dropdown|
|**22**|The status of every microwave link straight from the discovered configuration - active / inactive, configuration, hop type, capacity and endpoints - so you can find down or single-path links.|Txn dashboard - MW link panels|
|**23**|Capacity bands and hop-type distribution for microwave and UBR, to plan and balance backhaul.|Txn dashboard - capacity / hop-type charts|
|**24**|Compares the planned link design against the live configuration, surfacing missing links, capacity mismatches and misconfigurations with compliance metrics.|Txn dashboard - Planned vs Configured|

#### 3.6.3.4 Working the Inventory Grids (Steps 25-32)

The tour then opens the Network Truth Repository and teaches the controls every report shares.

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**25**|The single source of truth - the normalised inventory for every domain.|Sidebar - Network Truth Repository|
|**26**|Tree navigation to the database sheets for RAN, Transport, FTTH and Wireline.|Truth Repository - expand a repository|
|**27**|The master node inventory as an interactive data grid.|RAN Repository - Node|
|**28**|Show or hide individual columns to focus on the attributes you need and remove clutter.|Any report - Columns|
|**29**|Export the current, filtered view to CSV or Excel; the export mirrors exactly what is on screen.|Any report - Export|
|**30**|Sort any column ascending or descending; combine columns for multi-level sorting.|Any report - click a column header|
|**31**|Expand any row to reveal the full record - associations, status and configuration - without leaving the table.|Any report - row eye / expand icon|
|**32**|Filter the grid column by column - by Node ID, Cell ID, Site ID and more - to find specific records in seconds.|Any report - Filters|

#### 3.6.3.5 The Network Health Scorecard (Steps 33-49)

The longest segment opens the audit module and walks every validator in the Validation, Duplicate and Mapping families.

**Platform Tour, Step 33 - the Network Health Scorecard audit tree Platform Tour, Step 44 - the Duplicate Node Audit findings table**

|**Step 33**|**What the tour highlights (in the tool's words)** Your deep-dive into data-quality validation and auditing.|**Where it lives / how to reach it** Sidebar - Network Health Scorecard|
|---|---|---|

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**34**|Switch between the Validation, Duplicate and Mapping audit families.|Scorecard - family tabs|
|**35**|Each validator opens its own detailed report.|Scorecard - select a validator|
|**36**|An interactive table of findings: search, filter, sort and export the issues, expand a row for the full detail, or bulk-select rows for batch handling.|Scorecard - any audit report grid|
|**37**|Finds nodes missing mandatory configuration fields, so every node carries the data your operations and automation depend on.|RAN - Configuration Validator - Missing Field Detector|
|**38**|Validates each node's GPS coordinates, flagging missing or invalid values - a prerequisite for accurate mapping and stitching.|RAN - Configuration Validator - GPS Accuracy Audit|
|**39**|Validates hardware components and configuration, highlighting unsupported versions, incompatible modules and mismatches.|RAN - Configuration Validator - Hardware Health Check|
|**40**|Confirms every site identifier follows your naming standard for clean reporting and automation.|RAN - Configuration Validator - Site ID Integrity Check|
|**41**|Audits the IP plan for out-of-range, unassigned, overlapping or conflicting addresses across planes and domains.|RAN - Configuration Validator - IP Address Validator|
|**42**|Checks that every cell is mapped to its radio unit, flagging unmapped or conflicting links and surfacing NETIQ's suggested mapping.|RAN - Mapping Compliance Audit - Cell- to-RU Link Audit|
|**43**|Verifies records against your configured mapping and parameter rules, surfacing any entity that breaches the agreed standards.|RAN - Mapping Compliance Audit - Mapping Rule Checker|
|**44**|Detects the same node identity discovered more than once, so you can consolidate to a single clean, trusted entry.|RAN - Duplicate Detector - Duplicate Node Audit|
|**45**|Finds duplicate LTE cells (for example a repeated ECGI), graded by activity and recency so the most impactful rise to the top.|RAN - Duplicate Detector - 4G Duplicate Cell Audit|
|**46**|Finds duplicate NR cells (for example a repeated NCGI), keeping your 5G inventory unique and reliable.|RAN - Duplicate Detector - 5G Duplicate Cell Audit|
|**47**|Finds duplicate GSM cells (for example a repeated CGI), clearing legacy duplicates that distort counts and reporting.|RAN - Duplicate Detector - 2G Duplicate Cell Audit|

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**48**|Pinpoints IP addresses assigned more than once and lists the conflicting owners so you can resolve them quickly.|RAN - Duplicate Detector - Duplicate IP Finder|
|**49**|Detects hardware with duplicate serials or identities, helping reconcile asset records and catch tagging errors.|RAN - Duplicate Detector - Duplicate Equipment Audit|

#### 3.6.3.6 The Service Path Explorer (Steps 50-63)

The tour closes on the topology canvas, covering the BOQ cards, the map and topology views, the filters and the AI-inferred stitching telemetry.

**Platform Tour, Step 54 - the hierarchical Filters Intelligence panel**

#### Platform Tour, Step 60 - the AI Inferred Status (Neural Core Telemetry)

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**50**|The end-to-end topology canvas. Visualise how sites, nodes and links connect across every domain and trace any path from access to core.|Sidebar - Service Path Explorer Canvas|
|**51**|Explore connectivity interactively - pan, zoom and select any element to reveal its relationships, stitched paths and dependencies.|Canvas - pan / zoom / select|
|**52**|Bill-of-Quantity cards summarise the discovered quantities per domain - a quick, countable view that anchors planning and reconciliation.|Canvas - top summary cards|
|**53**|Narrow the canvas to exactly what matters. Filter by domain, circle, vendor, technology and entity type to cut through scale.|Canvas - Filters button|
|**54**|Browse filters as a hierarchy - drill from circle to site to node to cell - mirroring how the network is actually structured.|Filters Intelligence - Tree view|
|**55**|Prefer a flat view? Switch the same filters to a grid for fast multi-select and search across many items at once.|Filters Intelligence - Grid view|
|**56**|Flip the canvas to a geographic map to see sites and links in their real-world locations - perfect for spatial context and coverage.|Canvas - Nodes / Topo toggle|

|**Step**|**What the tour highlights (in the tool's words)**|**Where it lives / how to reach it**|
|---|---|---|
|**57**|Jump straight to any element. Search by site, node, link or ID and the canvas centres on it with its connections highlighted.|Canvas - Filter Site ID search|
|**58**|Click a site to open its detail panel - its nodes, cells, hardware, links and stitched relationships - without leaving the canvas.|Canvas - click a site|
|**59**|See how completely each site is stitched end-to- end - resolved versus pending relationships and the confidence behind them.|Canvas - Stitching Site Statistics|
|**60**|Shows which relationships were inferred by NETIQ rather than directly discovered, each with a confidence score.|Canvas - AI Inferred Status|
|**61**|Follow each service through its build stages and see where a path is complete, partial or pending.|Canvas - service pipeline|
|**62**|A consolidated count of the network assets discovered across all domains - your authoritative quantities for planning and audits.|Canvas - Bill of Quantity|
|**63**|Expand the BOQ into a detailed, tabbed breakdown by domain and entity type - ready to export for planning and procurement checks.|Canvas - expand the BOQ|
|**Tip: Run the tour once end-to-end on your first day, then use this manual as the reference you return to. The chapters that follow (Section 10 onward) document every screen the tour highlights, with full key- element tables and how-to steps.**|||

# 4 Core Features & How-To Guides

The chapters below document NETIQ’s six functional modules in the order you meet them in the sidebar: the real-time dashboards, the end-to-end topology canvas, the audit scorecard, the inventory repository, the AI inference engine and the decommission ledger. Each screen is documented with its in-product navigation path, a description, a key-element table and how-to steps.

## 4.1 Network Intelligence View — Dashboards

The Network Intelligence View is the operational heartbeat of the network and the landing area after login. It opens dashboard views for Radio, Transport, Microwave and UBR, each summarising the latest discovered state - node, cell and link counts, statuses, distributions and key indicators - refreshed every discovery cycle, so you always see the current picture across every domain.

### 4.1.1 The Radio ( RAN ) Dashboard

**Navigation:** Sign in - the RAN dashboard loads by default. Otherwise: left sidebar - Network Intelligence View - Radio Intelligence, with the Project Hub switcher set to RAN.

*Figure 3 - The Radio (RAN) dashboard*

Read this screen top to bottom and it tells a complete story: discovery volumes, whether today's dumps were processed, the loudest anomalies, what the AI inferred, and how the estate breaks down by node type and cell technology. Every number is a doorway into the report behind it.

#### 4.1.1.1 Discovered Inventories - the KPI strip

**Navigation:** Radio (RAN) Dashboard - the strip of cards across the top. Reach the dashboard via left sidebar - Network Intelligence View - Radio Intelligence (Project Hub = RAN); it also loads by default at sign-in.

The strip across the top summarises everything NETIQ has found. Click any card to load its aggregated counts and open the detailed metrics, charts and reports behind it.

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**NMS Discovery**|Count of network-management systems processed.|Yes|Click to open NMS metrics.|
|**Site Discovery**|Count of discovered physical sites.|Yes|Drill able.|
|**Node Discovery**|Count of discovered network nodes.|Yes|Drill able.|
|**Cell Discovery**|Count of discovered radio cells.|Yes|Drill able.|
|**Hardware Discovery**|Count of discovered hardware items.|Yes|Drill able.|

#### Radio dashboard - the discovered-inventory KPI strip (NMS, Site, Node, Cell and Hardware); click any card to drill in.

#### 4.1.1.2 Discovery Metrics drill-down

**Navigation:** Radio (RAN) Dashboard - click any KPI card in the top strip (NMS, Site, Node, Cell or Hardware) to open its inline metrics panel below the strip.

Clicking a KPI card opens an inline metrics panel for that entity - its vital signs in one place. For NMS, for example, the panel reports Total, New Discovered, Updated and Deleted counts, each with the previous value and the percentage change since the last cycle. Section 10.5 explains how these counts are produced.

**Discovery metrics drill-down - Total, New, Updated/Deleted counts for the selected KPI, each with its previous value and the change since the last cycle.**

#### 4.1.1.3 Health Overview card

**Navigation:** Radio (RAN) Dashboard - the Health Overview donut, on the left below the KPI strip (within the selected entity's discovery panel).

An at-a-glance read of your inventory's data health. A donut shows the health score as a percentage with a colour-coded status word - Good, Fair or Poor - and the card lists the Total, Deleted and Not-Updated counts plus a Health Progress bar. Clear colour bands make the status obvious - green for clean, amber for records needing attention and red for critical data quality issues - so you instantly know where to focus first.

**Health Overview card - the data-health donut with a colour-coded status (Good / Fair / Poor), the Total, Deleted and Not-Updated counts and a Health Progress bar.**

#### 4.1.1.4 Audit Insights

**Navigation:** Radio (RAN) Dashboard - the Audit Insights panel, in the middle of the row below the KPI strip.

A snapshot of configuration hygiene. The panel lists the Top 5 data-validation anomalies - for example **Missing Class attribute** , **Missing Hardware** , **Duplicate Cell 2G** , **Missing IP & Components** and **Duplicate IP** - each with a live count and a category tag (Configuration or

Data Quality). A "View All Issues" link opens the full audit. Use it to jump straight to the records that breach your standards.

**Audit Insights - the Top 5 data-validation anomalies with live counts and a Configuration / Data Quality tag, with a link to the full audit.**

#### 4.1.1.5 AI Inference

**Navigation:** Radio (RAN) Dashboard - the AI Inference panel, on the right of the row below the KPI strip.

Shows where NETIQ has intelligently inferred missing relationships and attributes from your own data, each with a confidence score. Site, Node and Cell tabs report the AI-inferred count and a breakdown - Total Sites, Correct Sites, Node-Only and Cell-Only - with percentages and a confidence bar. It fills the gaps raw dumps leave behind, enabling proactive maintenance.

**AI Inference - AI-inferred Sites, Nodes and Cells with totals, correct counts and a confidence breakdown.**

#### 4.1.1.6 Network Audit Overview

**Navigation:** Radio (RAN) Dashboard - the Network Audit Overview chart, in the lower-left of the dashboard.

A comprehensive current-versus-consistent view of data quality, drawn as a bar chart of **Total Issues** against **Consistent Count** for each audit category - Missing Class attribute, Missing Hardware, Duplicate Cell, Missing IP & Components, Duplicate IP, 2G Compliance, Duplicate Node, Duplicate Hardware, GPS issue, Missing Cell to RU and Nomenclature Issue. Below the chart, headline tiles show **Total Issues** , **Consistent Cases** and a **Consistency Rate** with a status word (for example 98% - Excellent). Use **Click bars for details** to drill straight into the offending records.

**Network Audit Overview - Total Issues against Consistent Count as a bar chart; click any bar to drill into the offending records.**

#### 4.1.1.7 Network IP Audit

**Navigation:** Radio (RAN) Dashboard - the Network IP Audit panel, in the lower-right of the dashboard.

The IP-layer view of your inventory: discovered IP addresses, subnet utilisation and addressing health across the User, Control and Management planes. Technology tabs (2G / 4G / 5G) switch the plane gauges - User Plane, Control Plane, M-Plane and NR-ENDC - and issue cards quantify problems such as Nodes With Missing IPs, Duplicate IPs, Missing Gateway, Missing VLAN and Missing Core Details. A short written insight summarises the worst offender and the overall plane health. Essential for spotting conflicts and exhaustion risk.

**Network IP Audit - plane-wise addressing health across the User, Control, M-Plane and NR-ENDC planes, switchable by 2G / 4G / 5G.**

#### 4.1.1.8 Node & Cell Distribution

**Navigation:** Radio (RAN) Dashboard - scroll to the foot of the page for the Node Distribution donut and the Cell Distribution bar chart.

- **Node Distribution -** a donut breaking nodes down by technology type (BTS, gNodeB, eNodeB, Ghost, SRANBs and more) with counts and percentages, so you can see your technology concentration and where to balance, diversify or modernise.

- **Cell Distribution -** a bar chart of cell counts by generation and duplex type (FDD / TDD / GSM across 2G / 4G / 5G), useful for coverage and capacity assessment and tracking modernisation progress.

Each distribution panel carries a download icon to export the chart image for reporting. Below the charts, per-element health cards (BTS, gNodeB, eNodeB and so on) show Total Nodes, a Health Score and the last sync time for each element type.

**In practice.** _A NOC shift lead opens the RAN dashboard at handover to confirm that today's dumps were processed (the gauge reads 100%) and to triage the top anomalies in Audit Insights before stand-up._

## 4.1.1.9 Node & Cell Change Tracking

**Navigation:** Radio (RAN) Dashboard - scroll below the Node & Cell Distribution charts to the per-element cards (BTS, gNodeB, eNodeB, Ghost, SRANBS, Cell 2G).

Each element card compares the latest cycle with the previous one and shows what changed. The card reports the **Total Nodes** (or Total Cells), the **Changed vs prev** count and a progress bar, then splits the changes into **Technology change** , **ID change** , **Name change** and **Stable** . Click a category to open the matching records. A record can appear in more than one change category.

*Figure 66 - Node & Cell Change Tracking cards: Technology, ID and Name changes versus the previous cycle*

|**Element / Field**|**Description**|**Remarks**|
|---|---|---|
|**Total Nodes / Total Cells**|Count of the element type in the latest cycle.|Card headline.|
|**Changed vs prev**|Records with at least one change since the previous cycle.|Timestamp shown at top-right.|
|**Technology change**|Node whose technology (for example 4G to SRAN) changed.|Not applicable to Ghost nodes and cells.|
|**ID change / Cell ID change**|Node ID or Cell ID changed for the same physical element.|Drill to the change report.|
|**Name change / Cell name change**|Node or cell name changed.|Drill to the change report.|
|**Stable**|Records unchanged since the previous cycle.|—|
|**View Ghost report**|On the Ghost card, opens the Ghost Nodes report; ID / Name changes are in the change report.|Ghost card only.|

**In practice.** _After a vendor re-homing, an operations analyst opens the SRANBS card, clicks_ **ID change** _and exports the list to confirm that every re-homed node kept its site and cells._

### 4.1.2 Switching Domains

NETIQ presents one work space for every transport layer. A single master control - the RAN / Txn switch in the top command bar - re-aggregates the whole dashboard, inventory tree and

audit menus for the domain you choose, without ever leaving the page. This section explains how to move between the radio (RAN) view and the transport (Txn) view, and how to narrow Transport to a single sub-domain.

**Domain & Type Selector - RAN / Txn toggle and Type dropdown**

_Figure - Domain & Type Selector (RAN / Txn toggle and Type dropdown)._

**Navigation:** Top-right of any screen - the RAN / Txn toggle and the Type dropdown.

The toggle is the master context control. Selecting Txn re-renders the KPI strip, charts and the Inventory and Audit menus for Transport elements; the Type dropdown then narrows Transport to Microwave only (MW), UBR only, or both (ALL). On the RAN side the Type indicator simply shows RAN. The selection persists as you navigate between modules, so you stay in the chosen domain until you switch back.

#### 4.1.2.1 Key elements on this screen

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**RAN / Txn toggle**|Switches the whole dashboard and report tree between RAN and Transport.|Yes|Two-state switch.|
|**Type dropdown**|Within Txn, selects ALL, MW or UBR (the RAN side shows RAN).|Yes|Context filter.|
|**Expand icon**|Opens the current view full- screen.|No||
|**Refresh / theme icon**|Re-pulls the latest processed data.|No||
|**User avatar**|Profile / sign-out and role indicator.|No||

#### 4.1.2.2 How to use it

1. Click Txn to move from the RAN view to Transport.

2. Open the Type dropdown and pick ALL, MW or UBR.

3. Watch the dashboard tiles, KPI strip and report menus update to the chosen context.

4. Click RAN at any time to return to the radio view.

**Result: The dashboard, KPI strip and report navigation are re-scoped to the chosen domain and sub-domain; the selection persists as you move between modules. In practice. A transmission planner toggles to Txn and selects MW to look only at microwave links, keeping RAN and UBR elements out of view while validating a microwave backhaul plan.**

### 4.1.3 The Transport, Microwave & UBR Dashboards

**Navigation:** Top command bar - set the Project Hub switcher to Txn, then choose the Type: ALL, MW or UBR.

*Figure 4 - The Transmission (Txn) dashboard, Type = ALL, with a discovery drill-down open*

In Txn mode the dashboard re-scopes to the transmission network. The Type dropdown chooses the layer to analyse - ALL for the combined backhaul picture, MW for microwave or UBR for ultra-broadband radio - and the KPI strip, health overview, audit insights and distribution charts all switch to that layer.

|**4.1.3.1  Transmission-  ** |**specific panels**|||
|---|---|---|---|
|**Element / Field** a|**Description**|**Mandatory**|**Remarks**|
|**Txn discovery KPIs** |NMS, Site, Node, Transmission-Link and Hardware discovery counts for the chosen layer.|Yes|Drill able like the RAN strip.|
|**Txn Audit Insights**|Top transmission anomalies - Orphan RAN Sites, Missing Txn Links, Duplicate Node, Orphan Trx Links, Non- Matched Freq HOP.|No|View All Issues link.|
|**Vendor-wise Node Distribution**|Bar chart of transmission nodes by OEM (for example Cambium, Ceragon).|No|Download icon.|
|**Node IP Version Distribution**|Donut of IPv4 versus IPv6 across the transmission estate.|No|Total in the centre.|
|**Capacity-wise Hop category**|Donut grouping links by capacity band (0-250, 251-500, 501-1000, 1001-2000, 2001- 4000).|No|Counts and percentages.|
|**Hop Type Distribution**|Bar chart of link configurations (1+0, 2+0 XPIC, 1+0 EBAND, 4+0 XPIC, MIMO) split MW / UBR.|No|Table toggle available.|
|**Note: The microwave link panels report the status of every microwave link straight from the discovered configuration - active / inactive, link configuration (1+0, 1+1, XPIC), hop type, capacity and endpoints - so you can quickly find down or single-path links that put your backhaul at risk.**||||

#### 4.1.3.2 Transmission Audit Insights

**Navigation:** Top command bar - Project Hub = Txn (Type = ALL / MW / UBR) - the Audit Insights panel below the KPI strip.

In Txn mode the Audit Insights panel lists the Top 5 transmission anomalies, for example **Missing Txn Links** (Configuration), **Non-Matched Freq. HOP** , **Non-Matched Channel BW. HOP** , **Duplicate Node** (Data Quality) and **Orphan Nodes** , each with a live count. **View All Issues** opens the Transport Audit Suite (Section 4.3.5).

*Figure 67 - Transmission Audit Insights: top 5 MW / UBR anomalies with live counts*

### 4.1.4 Planned vs Configured Analysis

**Navigation:** Top command bar - set the Project Hub to Txn, then scroll the Transmission dashboard to the Planned vs Configured Analysis.

The Planned-versus-Configured analysis compares the planned link design against what is actually discovered in the network. It surfaces missing links, capacity mismatches and misconfigurations, with compliance metrics that catch provisioning gaps before they cause connectivity issues.

*Figure 5 - Planned vs Configured link analysis (Txn)*

#### 4.1.4.1 What the analysis shows

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**Deployment KPIs**|Total Planned, Deployed & Matched, Deployed & Unmatched, Planned Not Deployed, Deployed Not Planned and Deployment Compliance.|Yes|Headline tiles.|
|**Planned Link Status**|Gauges for Match, Not Deployed and Mismatch against the planned link count.|No|Donut gauges.|
|**Deployment Breakdown**|Percentage bars for each deployment state.|No|Progress bars.|
|**Capacity KPIs**|Capacity Matched Links, Capacity Non-Matched, Capacity Compliance and Total Links.|No|Tiles.|
|**Capacity Matching by Circle**|Bar chart of matched versus non- matched links per circle.|No|Chart.|
|**Configuration Validation**|Match / mismatch percentages for Frequency, Channel Spacing, Modulation and Hop Type, with an average match score.|No|Stacked bars.|
|**In practice. A transmission planner reviews**||||

|**Element / Field**|**Description**|**Mandatory**|**Remarks**|
|---|---|---|---|
|**Deployment Compliance, spots that a block of planned links is "Planned Not Deployed", and feeds the export to the rollout team as a verified work list.**||||

#### 4.1.4.2 Reading the Deployment KPIs and Configuration Validation

The **Deployment KPIs** tiles classify every planned link: **Total Planned** , **Deployed & Matched** , **Deployed & Unmatched** , **Planned Not Deployed** , **Deployed Not Planned** and **Deployment Compliance** (Deployed & Matched ÷ Total Planned). **Planned Link Status** shows Match, Not Deployed and Mismatch as gauges, and **Deployment Breakdown** shows each state as a percentage bar of the planned total.

#### Figure 68 - Planned vs Deployed: Deployment KPIs, Planned Link Status and Deployment Breakdown (Txn)

**Configuration Validation** compares the logical parameters of matched links - **Frequency** , **Channel Spacing** , **Modulation** and **HOP Type** - and shows Match % against Mismatch % for each, with the **Avg Match** score at the top right. Click a bar to open the links that fail that parameter.

*Figure 69 - Configuration Validation: Planned vs Configured logical parameters for MW links Note:* Example values from the BR circle: 11,843 planned links, 5,784 Deployed & Matched, 3,521 Deployed & Unmatched, 2,538 Planned Not Deployed and 49% Deployment Compliance. "Planned Not Deployed" feeds the Missing Txn Links insight.

### 4.1.5 Understanding the Inventory Counts

The Total, New, Updated and Deleted counts that appear on the dashboards and in the discovery metrics panels all derive from NETIQ's daily delta import, which processes only the data that changed since the previous dump:

- **Total -** the full count of that entity currently held in the reconciled inventory.

- **New (Discovered) -** entities seen for the first time in the latest cycle.

- **Updated -** existing entities whose attributes changed in the latest cycle.

- **Deleted -** entities present before but absent from the latest dump; these move to the Decommission Ledger (Section 15).

- **Not Updated -** entities that did not appear in the latest delta and so were carried forward unchanged.

**Note:** Because the import is idempotent and delta-based, re-ingesting the same dump does not inflate the counts - records are updated in place rather than duplicated.

### 4.1.6 AI Intelligence (BETA) - AI/ML Audit Dashboards

**Navigation:** Left sidebar - Network Intelligence View - AI Intelligence (BETA). Each dashboard below opens as a card group; use the dashboard filter (blue funnel) to scope by circle and vendor.

AI Intelligence brings NETIQ's machine-learning audits into one place. Each dashboard combines a rule-based audit with an AI/ML prediction or suggestion, and keeps what was

discovered separate from what was inferred so every recommendation can be reviewed before it is accepted. The dashboards are in BETA: counts and model outputs should be validated before they are used as a source of truth.

|**Dashboard**|**Domain**|**What it answers**|**Section**|
|---|---|---|---|
|**Degraded Link Audit**|MW / UBR|Which links are healthy, at risk or degraded, and which are recovering?|4.1.6.1|
|**Frequency Deviation (Planned vs Configured)**|MW / UBR|Where does live configuration deviate from the planned link design?|4.1.6.2|
|**Missing Parameter Prediction**|RAN|Which mandatory parameters are missing, and what value is predicted?|4.1.6.3|
|**Duplicate Node & Cell Resolution**|RAN|Which duplicate is the correct record, and which should be removed?|4.1.6.4|
|**Baseline Parameter Audit**|RAN|Which cells deviate from the parameter baseline?|4.1.6.5|
|**Cell-to-RU Mapping Suggestion**|RAN|Which cells lack a radio unit, and which RRU is most likely?|4.1.6.6|
|**5G Upgrade Readiness**|RAN|Which non-5G sites can be upgraded, and how?|4.1.6.7|
|**GPS Suggestion**|RAN / Txn|Which sites lack coordinates, and where can they be imputed from?|4.1.6.8|

#### 4.1.6.1 Degraded Link Audit

Classifies every transmission hop from its link status signals. **Link Health Status Mix** is a donut of **Healthy** , **At Risk** and **Degraded** links with the healthy share in the centre ("Operational links account for 65.6% of total hops"). **Status & Prediction Signals** counts active links by signal class: **Strong Signal** , **Nodes In Range** , **Holding Status** , **Improving Signal** , **Recovering States** , **Holding Steady** and **Critical Down Signal** , with the total of classified signal states.

*Figure 70 - Degraded Link Audit: Link Health Status Mix and Status & Prediction Signals In practice.* _A transmission engineer filters to Critical Down Signal, exports the hops and cross-checks them with the "This link is feeling weak" Quick Idea before raising field tickets._

#### 4.1.6.2 Frequency Deviation - Planned vs Configured

**Validation Outcome** shows all compared links (for example 24,253) split into validated and deviating. **Deviation Breakdown** ranks the top 10 deviation categories, with the remainder grouped as Other: **Unplanned Link (Likely New)** , **Unplanned Link (Partial)** , **Modulation Deviation** , **Unplanned Link (Match Gap)** , **Missing Link** , combined deviations (Modulation + Frequency + Channel Spacing), **Frequency Deviation** , and **Out of Scope (Vendor Not in Live Report)** .

*Figure 71 - Frequency Deviation: Validation Outcome and Deviation Breakdown (top 10 categories)*

#### 4.1.6.3 Missing Parameter Prediction (RAN)

Finds RAN records with missing mandatory attributes and predicts the missing value from related records. **Select Prediction Type** filters to All, 2G, 4G, 5G or HW predictions. **Prediction Insights** lists the predicted attribute sets with counts, for example **earfcn** , **mcc, mnc** , **cabinet_product_name** , **latitude, longitude** , **tac, earfcn** and multi-attribute combinations.

*Figure 72 - Missing Parameter Prediction: prediction type selector and Prediction Insights*

#### 4.1.6.4 Duplicate Node & Cell Resolution

Extends the Duplicate Detector (Section 4.3.3) by resolving each duplicate. Tiles report **Total Nodes** , **Dup Node IDs** , **Dup Cells** and **Correct Records** (predicted identifiers). **Node ID Resolution Outcome** and **Cell Name Resolution Outcome** split each duplicate group into **Correct Node ID / Cell Identified** , **Having Issue** , **Removed Node / Cell** and **Manual Validation Required** .

*Figure 73 - Duplicate Node & Cell Resolution: outcomes for duplicate Node IDs and Cell Names Note:* Records in **Manual Validation Required** were not resolved automatically and need human review before any change is made at source.

#### 4.1.6.5 Baseline Parameter Audit

Compares cell parameters with the approved baseline. **Deviation by Parameter** shows the number of deviating cells per parameter - for example **Bandwidth DL** , **Bandwidth UL** , **EARFCN DL** and **EARFCN UL** . Click a bar for the deviating cells and their baseline values.

*Figure 74 - Baseline Parameter Audit: deviation count by parameter*

#### 4.1.6.6 Cell-to-RU Mapping Suggestion

Extends the Cell-to-RU Link Audit (Section 4.3.4.1). Tiles report **Audited Cells** , **Hardware Mapped** (with % completeness), **Missing HW** and **AI Auto-Suggested** . **Mapping Completeness & AI Output** splits cells into Hardware Mapped, AI Auto-Suggested (High Conf), AI Auto-Suggested (Low Conf) and Unmapped Missing HW. **Top AI Suggested RRU Types** ranks the radio-unit models most often predicted for the missing hardware (model learning: multi-report frequency).

*Figure 75 - Cell-to-RU Mapping Suggestion: mapping completeness, AI output and top suggested RRU types 4.1.6.7  5G Upgrade Readiness (Technology Upgrade Suggestion) 5G Not Available Status Overview* classifies all sites: **5G Active - No Upgrade Needed** , **5G Not Available (Target Sites)** , **Ghost Node** , **Site No Longer Present** and **Unknown Hardware** . **5G Upgrade Readiness Breakdown** classifies the target sites by upgrade path: **Ready to Upgrade to 5G** , **HW Available / Compatible (SW Upgrade)** , **HW Not Available / Compatible (HW Swap)** , **Partial Upgrade Possible** and **Unknown Hardware** .

*Figure 76 - 5G Upgrade Readiness: readiness breakdown and 5G-not-available status overview In practice.* _A planner exports the "Ready to Upgrade to 5G" and "HW Available / Compatible (SW Upgrade)" sites as the first-wave rollout list, and the "HW Swap" sites as the hardware budget input._

#### 4.1.6.8 GPS Suggestion

Imputes missing site coordinates from other reports. Tiles show **Total Sites** , **GPS Suggested** and **GPS Not Identified** . **GPS Suggestion by Source Report** shows where each suggestion came from (RAN Site Report, 2G / 4G / 5G Cell Report, Transmission Site Report, Planned vs

Configured Link Report). **Technology-wise GPS Status** shows the share imputed for 2G, 4G and 5G nodes, and **Circle-wise GPS Suggestion Summary** lists Total Sites, GPS Suggested, GPS Not Identified and Success Rate per circle.

*Figure 77 - GPS Suggestion: source report, technology-wise status and circle-wise summary Note:* Suggested coordinates are proposals. They also feed the site-location logic of service stitching (Section 4.2.7), so accepting them improves map placement and geo-based stitching.

## 4.2 Service Path Explorer Canvas — Topology & Stitching

**Navigation:** Left sidebar - Service Path Explorer Canvas. The page opens as "NetIQ Stitching - NOC Operations Platform".

The Service Path Explorer is an interactive canvas for visualising and tracing end-to-end connectivity. Follow a service from RAN access, through transport / microwave and FTTH, all the way to the core - with NETIQ's stitched and inferred relationships drawn for you. It is ideal for impact analysis, dependency checks and spotting single points of failure.

*Figure 6 - Service Path Explorer Canvas - BOQ summary cards above the topology map*

Since v3.5 the canvas shows the AI-driven stitching result for every RAN service (4G / 5G, User / Control / Management plane): the KPI strip and legend include the **Suggested** state, each service carries a **confidence score** , and an animated service path shows every hop from RAN to Core. The stitching rules are summarised in Section 4.2.7; the full logic is in the Solution Document v3.3 §9.10 and Technical Solution Document v1.2 §5.6.

*Figure 78 - Service Path Explorer: stitching KPI strip (Total Sites, Fully Stitched, Partial, Unresolved, Suggested, Stitch %) above the Map View*

### 4.2.1 BOQ Domain Cards

**Navigation:** Service Path Explorer Canvas - the Bill-of-Quantity cards across the top of the page. Reach it via left sidebar - Service Path Explorer Canvas.

Across the top, Bill-of-Quantity (BOQ) / KPI cards summarise the stitched estate - a quick, countable view that anchors planning and reconciliation. They report **Total Sites** , **Fully Stitched** , **Partial** , **Unresolved** , **Suggested** and the overall **Stitch %** .

|**KPI tile**|**Meaning**|
|---|---|
|**Total Sites**|RAN sites in scope (Live NOC).|
|**Fully Stitched**|Sites whose services are traced end to end with confirmed evidence (score ≥ 80).|
|**Partial**|At least one segment filled by an IP cloud or a suggestion (score 70- 79).|
|**Unresolved**|The path cannot be traced beyond the last confirmed segment (score < 30).|
|**Suggested**|AI-inferred path awaiting field confirmation (score 30-69).|
|**Stitch %**|Fully stitched sites as a share of total sites.|

### 4.2.2 Map View and Topology View

**Navigation:** Service Path Explorer Canvas - the central canvas; use the Nodes / Topo toggle to switch between the geographic Map view and the Topology graph.

The central canvas has Overview and Report tabs and a Map View / Advanced Topology area. A Nodes / Topo toggle flips between two ways of seeing the network:

- **Topology (Topo) -** an interactive node graph: pan, zoom and select any element to reveal its relationships, stitched paths and dependencies in a single view.

- **Map (Nodes) -** a geographic map showing sites and links in their real-world locations - perfect for spatial context, clustering and coverage views. An "India Map" button frames the national view.

A legend explains the colours - **Stitched** , **Partial** , **Suggested** and **Unresolved** for status, and **MW** , **UBR** , **Fibre** and **L2/L3** for transport type. A topology search field ("Filter Site ID") jumps straight to any site, node or link and centres the canvas on it with its connections highlighted.

The Map View header reports **Nodes** , **Stitched** and **SVC** (services) for the current view. At national zoom, circle pins (GJ, MH, BR, ...) carry the site count and are coloured by dominant state; zooming in clusters sites by layer ("Cluster Engine - Layer Z4") and then draws the stitched links coloured by transport type ("Network Engine - Layer Z12 - 264 chain hops"). The **Map View Details** panel on the right is an inventory stream for the view: **RAN** (eNodeB, gNodeB, SRAN), **Transport** (Microwave, UBR, Fiber) and **Core** (Control Plane, User Plane, Abis 2G).

*Figure 79 - Map View at national zoom: circle pins by stitch state and the Map View Details inventory stream Figure 80 - Map View zoomed in: stitched chain hops coloured by MW, UBR, Fiber and L2/L3 Legend:* Status: **Stitched** (green), **Partial** (amber), **Suggested** (purple), **Unresolved** (red). Transport: **MW** (red), **UBR** (purple), **Fiber** (green), **L2/L3** (blue).

### 4.2.3 Filters Intelligence

**Navigation:** Service Path Explorer Canvas - click the Filters button to open the Filters Intelligence panel, then switch between the Tree and Grid views. Po The Filters button opens the Filters Intelligence panel, which narrows the canvas to exactly what matters - by domain, circle, vendor, technology and entity type. The same filters can be browsed two ways - a hierarchical tree (drill from Radio Access Network through Transport Network to Core Network) and a flat grid for fast multi-select. Selections appear as chips; click Apply Filters to redraw the canvas.

### 4.2.4 Site Details, Statistics & AI-Inferred Status

**Navigation:** Service Path Explorer Canvas - click any site on the canvas to open its detail panel, the Stitching Site Statistics and the AI Inferred Status.

- **Selected site detail -** click a site to open its profile - nodes, cells, hardware, links and stitched relationships - without leaving the canvas. A Map Intelligence summary reports the Stitching Health (percentage of verified paths) and an Inventory Distribution of RAN Sites and Transport Nodes.

- **Stitching Site Statistics -** a technology-wise breakdown of how completely each site is stitched end-to-end - resolved versus pending relationships.

- **AI Inferred Status (Neural Core Telemetry) -** which relationships were inferred rather than discovered, each with a confidence score, split into Suggested, Partial, Unresolved and Stitched.

Clicking a site marker opens the **service panel** : the technology badge (for example 2G/4G/5G), the circle and site name, and two actions - **PATH** (draws the service path on the map and opens the animated view, Section 4.2.6) and **AUDIT** (opens the stitching audit for the site). The panel shows the **Service Instance Identifier** , the **State** (Stitched, Partial, Suggested, Unresolved),

the **Confidence** (for example "80% Match") and a **Technical Intelligence** section with the hop details.

#### Figure 81 - Site service panel: PATH and AUDIT actions, Service Instance Identifier, State and Confidence

### 4.2.5 Stitch States

**Navigation:** Service Path Explorer Canvas - the status legend on the canvas, the KPI strip and the State field of the service panel.

|**State**|**Score**|**Meaning**|
|---|---|---|
|**Fully Stitched**|≥ 80|The end-to-end path was completely resolved across all domains with confirmed evidence.|
|**Partial**|70 - 79|Some links are resolved; at least one gap is filled by an IP cloud or a suggestion.|
|**Suggested**|30 - 69|An AI-inferred path; TX suggestion flag = Y; needs field confirmation.|
|**Unresolved**|< 30|The path could not be traced beyond the last confirmed segment.|
|**Error**|—|A conflict or data problem prevented stitching; investigate the underlying records.|

**In practice.** _Planning a maintenance window, an engineer searches the canvas for a transport node, sees every RAN site that rides on it, and quantifies the blast radius before approving the change._

### 4.2.6 Animated Service Path View

**Navigation:** Service Path Explorer Canvas - select a site - PATH, or Smart Filter - "Inspect E2E service pipeline flow".

The animated view draws the selected service as lanes from left to right - **RAN** , **TRANSPORT** , **ACCESS** , **AGGREGATION** and **CORE** - with animated flows on every hop. Each connector is labelled with its segment type and each node with its name and site.

*Figure 82 - Animated Service Path View: RAN → Transport → Access → Aggregation → Core with AI-inferred nodes*

|**On-screen item** a|**Meaning**|
|---|---|
|**INTERNAL (RAN→MW)** |Internal link between the RAN node and its parent MW / UBR / FTTH node on the same site.|
|**INTERNAL (MW→ACCESS POP)**|Internal link from the last transmission node to the first Wireline node (L2 Access POP).|
|**L2 CIRCUIT (ACCESS POP→AGGR ROUTER)**|L2 circuit from the Access POP to the Aggregation router (AGW); a dashed / cloud segment where no physical link exists.|
|**L3 CIRCUIT (AGGR ROUTER→CORE)**|L3 circuit or IP cloud from the AGW to the Core node (SGW / UPF for user plane, MME / AMF for control plane).|
|**AI INFERRED badge**|The node or link was proposed by the stitching AI audit, not discovered directly.|
|**Default_AGW / Default_AP**|Placeholder created when no AGW / Access POP could be identified from configuration.|
|**MISSING_CORE**|The destination Core node IP was not found in the Core IP report.|

### 4.2.7 How NETIQ Stitches a Service

You do not need the full rule set to use the canvas, but knowing the order of evaluation explains why a service is Stitched, Partial, Suggested or Unresolved. The complete logic is in the Solution Document v3.3 §9.10.

1. **Service entity.** Every RAN IP record becomes a service keyed by Node ID : Technology : Plane : IP (for example MRBTS-90550:4G:UP:100.120.0.90).

2. **Parent transmission.** NETIQ checks, in order: a direct Wireline connection; a collocated MW node chosen by VLAN-group match (100%, ≥ 80%, ≥ 70%); a UBR node; an FTTH ONT; an MW node with a free port within 100 m. One parent per RAN node is used for all its services.

3. **Hop chain.** The MW / UBR / FTTH chain is followed to the first site with a Wireline node; for MW the VLAN must be present on every hop.

4. **L2 / AGW.** If the RAN gateway IP is configured on the first Wireline node it is the AGW (L3); if only the VLAN is present it is the L2 Access POP and the AGW is found through the Wireline links or an IP cloud.

5. **Core.** The AGW is connected to the Core node by a physical Wireline link or an IP cloud.

6. **Score and audit.** The path is scored 0-100; Partial and Unresolved services go to the AI audit, which suggests links from free ports, planning data or geo-proximity (6 km, then 10 km).

|**Audit flag / remark**|**What it means for you**|
|---|---|
|**VLAN_MISMATCH**|No transmission port carries enough of the RAN VLANs (below 70%).|
|**NO_TX_NODE**|No MW, UBR or FTTH node at or near the RAN site.|
|**MISSING_TX_HOP**|The RAN VLAN disappears on an intermediate MW hop.|
|**MISSING_AGW**|The gateway IP is not configured on any Wireline node; Default_AGW is shown.|
|**MISSING_CORE**|The Core destination IP was not found.|
|**Link Created as per Planning; Inventory Mismatch**|A link was taken from planning data because port inventory does not confirm it.|
|**Link Created as per GEO Location Mapping using 6KM / 10KM radius**|A link was suggested from the nearest site carrying the RAN VLAN.|
|**Link Identified but Frequency Not Matched**|The planned link exists but TX / RX frequencies differ between the two ends.|

## 4.3 Network Health Scorecard — Audits

**Navigation:** Left sidebar - Network Health Scorecard. The page opens as "Network Health Scorecard - Data integrity, compliance checks & validation".

The Network Health Scorecard is your deep dive into data-quality validation and auditing. It opens as a clear visual tree: branch lines guide you from each audit family down to the individual validators. Every audit opens as an interactive table - search, filter, sort and export the findings, expand a row for the full detail, or bulk-select rows for batch handling. This chapter documents every validator, each with its own screen and the columns it exposes.

### 4.3.1 How the Scorecard is Organised

Three top-level tabs switch between the audit families, mirrored in the sidebar for both RAN and the Transport Audit Suite:

- **Validation -** completeness and correctness checks (missing attributes, GPS, hardware, Site ID, IP).

- **Duplicate -** uniqueness checks that find the same identity discovered more than once.

- **Mapping -** relationship and rule-compliance checks (cell-to-radio-unit, mapping rules).

### 4.3.2 RAN - Configuration Validator (Validation family)

#### 4.3.2.1 Missing Field Detector

**Navigation:** Network Health Scorecard - RAN - Configuration Validator - Missing Field Detector (Validation tab)

*Figure 7 - Missing Field Detector (Missing Attributes audit)*

Finds nodes that are missing mandatory configuration fields. Use it to spot incomplete records and ensure every node carries the data your operations and automation depend on. Each row names the entity, the report it came from and the precise attribute and class that are missing, with a plain-language remark.

**Columns typically include:** Circle, Entity ID, Entity Name, Report Name, Site ID, Missing Attribute, Missing Class, Remark.

#### 4.3.2.2 GPS Accuracy Audit

**Navigation:** Network Health Scorecard - RAN - Configuration Validator - GPS Accuracy Audit

*Figure 8 - GPS Accuracy Audit*

Validates each node's geographic coordinates, flagging missing or invalid GPS. This is critical for mapping, coverage and physical site management - and a prerequisite for accurate topology and stitching. A Status column marks each node Pass or Failed, with the node type and source EMS.

**Columns typically include:** Circle, Node Name, Site ID, Latitude, Longitude, Status, Node Type, EMS IP, EMS Name.

#### 4.3.2.3 Hardware Health Check

**Navigation:** Network Health Scorecard - RAN - Configuration Validator - Hardware Health Check

*Figure 9 - Hardware Health Check*

Validates hardware components and their configuration, highlighting unsupported versions, incompatible modules and mismatches across your equipment base. It shows which boards are present against what is expected and lists the missing information.

**Columns typically include:** Circle, Node ID, HW Boards Present, Missing Info, Status, Site ID, Node Type.

#### 4.3.2.4 Site ID Integrity Check

**Navigation:** Network Health Scorecard - RAN - Configuration Validator - Site ID Integrity Check

*Figure 10 - Site ID Integrity Check*

Confirms that every site identifier follows your naming standard, so sites are correctly named for reporting, automation and clean alignment across systems. Non-conforming identifiers are flagged with their supported technology and status.

**Columns typically include:** Circle, Node ID, Node Name, Cell Site ID, Supported Technology, Status, Latitude.

#### 4.3.2.5 IP Address Validator

**Navigation:** Network Health Scorecard - RAN - Configuration Validator - IP Address Validator

*Figure 11 - IP Address Validator*

Audits the IP plan for out-of-range, unassigned, overlapping or conflicting addresses across planes and domains - keeping your addressing clean, consistent and conflict-free. Each row ties an address to its node, subnet, gateway and VLAN.

**Columns typically include:** Circle, Site ID, Node ID, Node Name, Subnet Mask, Gateway IP, VLAN ID.

### 4.3.3 RAN - Duplicate Detector (Duplicate family)

#### 4.3.3.1 Duplicate Node Audit

**Navigation:** Network Health Scorecard - RAN - Duplicate Detector - Duplicate Node Audit (Duplicate tab)

*Figure 12 - Duplicate Node Audit*

Detects duplicate node records - the same node identity discovered more than once - so you can consolidate to a single clean, trusted entry. A Count column shows how many times each identity appears, alongside the duplicated attribute and value.

**Columns typically include:** Circle, Node ID, Node Name, Attribute, Duplicate Value, Count, Site ID, Node Type, EMS IP.

#### 4.3.3.2 4G Duplicate Cell Audit

**Navigation:** Network Health Scorecard - RAN - Duplicate Detector - 4G Duplicate Cell Audit

*Figure 13 - 4G Duplicate Cell Audit*

Finds duplicate LTE cells, such as a repeated ECGI or identity, graded by activity and recency so the most impactful duplicates rise to the top.

**Columns typically include:** Circle, Node ID, Cell ID, Cell Name, Attribute, Duplicate Value, Count, Site ID, EMS IP.

#### 4.3.3.3 5G Duplicate Cell Audit

**Navigation:** Network Health Scorecard - RAN - Duplicate Detector - 5G Duplicate Cell Audit

*Figure 14 - 5G Duplicate Cell Audit*

Finds duplicate NR cells, such as a repeated NCGI or identity, helping keep your 5G inventory unique and reliable.

**Columns typically include:** Circle, Node ID, Cell ID, Cell Name, Attribute, Duplicate Value, Count, Site ID, EMS IP.

#### 4.3.3.4 2G Duplicate Cell Audit

**Navigation:** Network Health Scorecard - RAN - Duplicate Detector - 2G Duplicate Cell Audit

*Figure 15 - 2G Duplicate Cell Audit*

Finds duplicate GSM cells, such as a repeated CGI, clearing legacy duplicates that distort counts and reporting.

**Columns typically include:** Circle, Cell ID, Cell Name, Node ID, BSC ID, BSC Name, Attribute, Duplicate Value, Count.

#### 4.3.3.5 Duplicate IP Finder

**Navigation:** Network Health Scorecard - RAN - Duplicate Detector - Duplicate IP Finder

*Figure 16 - Duplicate IP Finder*

Pinpoints IP addresses assigned more than once across the network - a frequent source of conflicts - and lists the conflicting owners so you can resolve them quickly.

**Columns typically include:** Circle, Node ID, Node Name, IP Address, Site ID, Count, EMS IP, EMS Name.

#### 4.3.3.6 Duplicate Equipment Audit

**Navigation:** Network Health Scorecard - RAN - Duplicate Detector - Duplicate Equipment Audit

*Figure 17 - Duplicate Equipment Audit*

Detects hardware discovered with duplicate serials or identities, helping you reconcile asset records and catch data-entry or tagging errors.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Board Name, Board Serial, Count, EMS IP, EMS Name.

### 4.3.4 RAN - Mapping Compliance Audit (Mapping family)

#### 4.3.4.1 Cell-to-RU Link Audit

**Navigation:** Network Health Scorecard - RAN - Mapping Compliance Audit - Cell-to-RU Link Audit (Mapping tab)

*Figure 18 - Cell-to-RU Link Audit*

Checks that every cell is correctly mapped to its radio unit, flagging unmapped or conflicting cell-to-RU relationships - and surfacing NETIQ's suggested mapping for the gaps.

**Columns typically include:** Circle, Node ID, Node Name, Cell ID, Cell Name, Site ID, Node Type, RU Name, RU Serial Number.

#### 4.3.4.2 Mapping Rule Checker

**Navigation:** Network Health Scorecard - RAN - Mapping Compliance Audit - Mapping Rule Checker

*Figure 19 - Mapping Rule Checker*

Verifies records against your configured mapping and parameter rules (for example one MRBTS mapped to multiple BTS IDs), surfacing any entity that breaches the agreed standards with a compliance status and an explanatory remark.

**Columns typically include:** Circle, BSC Name, BSC ID, Node ID, Node Type, Compliance Status, Remarks.

### 4.3.5 Transport Audit Suite

#### 4.3.5.1 Transport Audit Suite (MW Audit Reports)

**Navigation:** Network Health Scorecard - Transport Audit Suite

*Figure 20 - Transport Audit Suite (MW Audit Reports)*

The Transport Audit Suite applies the same validation, duplicate and mapping discipline to the transmission domain. Its tabs cover MW Node Validation, MW Hardware Validation, MW Link Audit and UBR Link Audit, so backhaul data is held to the same standard as RAN.

**Columns typically include:** Circle, Node / Link ID, endpoint and equipment details, validation status and remarks (varies by tab).

### 4.3.6 Working an Audit Finding

1. Choose the family tab (Validation, Duplicate or Mapping) and the specific validator in the sidebar.

2. Use the column filters to narrow to your circle, technology or a specific node.

3. Expand a row to read the full finding, including the exact attribute or rule that failed.

4. Export the filtered list to hand to the team that owns the source data.

5. Fix at source; the finding clears automatically once the corrected dump is ingested on the next cycle.

**In practice.** _An auditor works the highest-volume Missing Field Detector findings first, exports them per circle, and watches the count fall on the dashboard the next morning as corrections flow in._

## 4.4 Network Truth Repository — Inventory

**Navigation:** Left sidebar - Network Truth Repository, then expand the relevant repository: RAN, TXN (Transport), FTTH or Wireline.

The Network Truth Repository is your single source of truth. Its tree navigation leads to the normalised database sheets for nodes, cells, hardware, ports, links and IP across every domain - every record discovered from the vendor dumps and reconciled into one consistent model. Every report uses the common toolbar from Section 7.3 (Columns, Filters, Export, Advanced, sort, row-expand, pagination). This chapter documents each report with its own screen.

### 4.4.1 RAN Repository

#### 4.4.1.1 Node Reports - All Nodes

*Figure 21 - RAN Node Reports - All Nodes*

The master node inventory across all technologies. Filter by the technology tab or search for any node; each row carries its identity, the site it belongs to, where that site information came from, and its physical location.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Site Source, Latitude, Longitude, Location Source, Cabinet Name.

#### 4.4.1.2 BTS Report (2G)

**Navigation:** Network Truth Repository - RAN Repository - Node - BTS

*Figure 22 - RAN Node Report - BTS (2G)*

The 2G base-station inventory, listing every BTS with its identity, site and location.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Site Source, Latitude, Longitude, Location Source.

#### 4.4.1.3 eNodeB Report (4G)

**Navigation:** Network Truth Repository - RAN Repository - Node - eNodeB

*Figure 23 - RAN Node Report - eNodeB (4G)*

The 4G base-station inventory (eNodeB nodes), with the same identity, site and location columns.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Site Source, Latitude, Longitude, Location Source.

#### 4.4.1.4 gNodeB Report (5G)

**Navigation:** Network Truth Repository - RAN Repository - Node - gNodeB

*Figure 24 - RAN Node Report - gNodeB (5G)*

The 5G base-station inventory (gNodeB nodes).

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Site Source, Latitude, Longitude, Location Source.

#### 4.4.1.5 SRAN Report

**Navigation:** Network Truth Repository - RAN Repository - Node - SRAN

*Figure 25 - RAN Node Report - SRAN*

Combined multi-technology Single-RAN nodes that carry more than one generation on shared hardware.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Site Source, Latitude, Longitude, Location Source.

#### 4.4.1.6 Ghost Nodes

**Navigation:** Network Truth Repository - RAN Repository - Node - Ghost Nodes

*Figure 26 - RAN Node Report - Ghost / Orphan Nodes*

Nodes discovered without a complete expected profile, flagged for investigation. Use this list to track down and reconcile records that do not fit the standard model.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Site Source, Latitude, Longitude, Location Source.

#### 4.4.1.7 Cell Reports - 2G

**Navigation:** Network Truth Repository - RAN Repository - Cell - 2G

*Figure 27 - RAN Cell Report - 2G Cells*

The 2G (GSM) cell inventory, with each cell tied to its BTS / BSC and carrying its frequency and area-code attributes.

**Columns typically include:** Circle, BSC / Node ID, Node Name, BTS Name, Cell ID, Cell Name, 2G Frequency, NCC, LAC.

#### 4.4.1.8 Cell Reports - 4G

**Navigation:** Network Truth Repository - RAN Repository - Cell - 4G

*Figure 28 - RAN Cell Report - 4G Cells*

The 4G (LTE) cell inventory, with cell identity, parent node, site and frequency attributes such as EARFCN.

**Columns typically include:** Circle, Node ID, Cell ID, Cell Name, Site ID, EARFCN and related cell attributes.

#### 4.4.1.9 Cell Reports - 5G

**Navigation:** Network Truth Repository - RAN Repository - Cell - 5G

*Figure 29 - RAN Cell Report - 5G Cells*

The 5G (NR) cell inventory, with NR cell identity, parent node and frequency attributes.

**Columns typically include:** Circle, Node ID, Cell ID, Cell Name, Site ID and NR cell attributes.

#### 4.4.1.10 Hardware Report

**Navigation:** Network Truth Repository - RAN Repository - Hardware

*Figure 30 - RAN Hardware Report*

The discovered RAN hardware inventory - boards and modules with their models and serial numbers, tied to their parent node.

**Columns typically include:** Circle, Node ID, Board Name, Board Serial, Model, Site ID.

#### 4.4.1.11 Cabinet Report

*Figure 31 - RAN Cabinet Report*

The cabinet view of RAN hardware, showing how boards are arranged within each cabinet.

**Columns typically include:** Circle, Node ID, Cabinet Name, board / slot detail.

#### 4.4.1.12 IP Data Report

**Navigation:** Network Truth Repository - RAN Repository - IP Data

*Figure 32 - RAN IP Data Report*

The RAN IP inventory - discovered IP addresses and their plane / interface assignments per node.

**Columns typically include:** Circle, Node ID / Name, IP Address, plane / interface and related addressing fields.

#### 4.4.1.13 Core / Network IP Report

**Navigation:** Network Truth Repository - RAN Repository - IP Data - Core Network

*Figure 33 - RAN Core / Network IP Report*

The core-network IP view of the RAN IP inventory, isolating core-facing addressing.

**Columns typically include:** Circle, Node ID / Name, IP Address and core addressing fields.

### 4.4.2 TXN (Transport) Repository

#### 4.4.2.1 Site Report Navigation

Network Truth Repository - TXN Repository - Site

*Figure 34 - Transport Site Report*

The transmission site inventory, with each site's identity, location and hierarchy.

**Columns typically include:** Circle, Site ID, Site Name, location and hierarchy fields.

#### 4.4.2.2 Node Report

**Navigation:** Network Truth Repository - TXN Repository - Node

*Figure 35 - Transport / MW-UBR Node Report*

The transmission node inventory across microwave and UBR, with node identity, site and equipment context.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, vendor / model and location.

#### 4.4.2.3 Hardware Report

*Figure 36 - MW / Transport Hardware Report*

The microwave / transport hardware inventory, listing equipment with its models and serial numbers.

**Columns typically include:** Circle, Node ID / Name, Site ID, Board / Equipment, Model, Serial.

#### 4.4.2.4 Port Report

**Navigation:** Network Truth Repository - TXN Repository - Hardware - Port

*Figure 37 - Transport Port Report*

The transport port inventory, showing the ports on each transmission device.

**Columns typically include:** Circle, Node ID, Port, type and status fields.

#### 4.4.2.5 MW Link Report

**Navigation:** Network Truth Repository - TXN Repository - Link (MW) - MW Link Report

*Figure 38 - MW Link Report*

The complete microwave link inventory - every link with its identifier, the equipment at each end, the vendor and the two sites it connects.

**Columns typically include:** Circle, Link ID, Link Name, Equipment 1 Model, Equipment 2 Model, Vendor, Site 1, Site 2.

#### 4.4.2.6 UBR Link Report

*Figure 39 - UBR Link Report*

The ultra-broadband-radio link inventory, with the same link, equipment, vendor and endpoint detail as the MW report.

**Columns typically include:** Circle, Link ID, Link Name, Equipment Model, Vendor, Site 1, Site 2.

#### 4.4.2.7 IP Report

**Navigation:** Network Truth Repository - TXN Repository - IP Data

*Figure 40 - MW / Transport IP Report*

The transmission IP inventory - discovered IP addresses across the backhaul estate.

**Columns typically include:** Circle, Node ID / Name, IP Address and addressing fields.

#### 4.4.2.8 VLAN Report

**Navigation:** Network Truth Repository - TXN Repository - VLAN

*Figure 41 - Transport VLAN Report*

The transmission VLAN inventory, mapping VLANs across transport nodes.

**Columns typically include:** Circle, Node ID / Name, VLAN ID and related fields.

#### 4.4.2.9 Planned vs Configured Link Report

**Navigation:** Network Truth Repository - TXN Repository - Planned Vs Config

*Figure 42 - Planned vs Configured MW / UBR Link Report*

The record-level planned-versus-configured comparison behind the dashboard analysis in Section 10.4, listing each planned link against its live configuration and flagging matches, mismatches and gaps.

**Columns typically include:** Circle, Planned Link, Planned / Configured Hop, capacity and match-status fields.

### 4.4.3 FTTH Repository

#### 4.4.3.1 Node Inventory

**Navigation:** Network Truth Repository - FTTH Repository - Node

*Figure 43 - FTTH Node Inventory*

A complete inventory of FTTH nodes including NE details, location and network hierarchy. A Sync control refreshes the view.

**Columns typically include:** NE ID, NE Name, FTTH ID, OLT Name, Site ID, NE Location, Type (e.g. FTTH_OLT), Model, Manufacturer.

#### 4.4.3.2 Hardware Report

**Navigation:** Network Truth Repository - FTTH Repository - Hardware

*Figure 44 - FTTH Hardware Inventory*

The FTTH hardware inventory - the boards and modules within each fibre-access node.

**Columns typically include:** NE ID / Name, Site ID, Board / Card, Model, Serial.

#### 4.4.3.3 Link Report

*Figure 45 - FTTH Link Report*

The FTTH link inventory, capturing the fibre links between access nodes.

**Columns typically include:** NE ID / Name, Link, endpoint and capacity fields.

#### 4.4.3.4 Port Report

*Figure 46 - FTTH Port Report*

The FTTH port inventory, listing the ports on each fibre-access device.

**Columns typically include:** NE ID / Name, Port, type and status fields.

### 4.4.4 Wireline Repository

#### 4.4.4.1 Node Inventory

**Navigation:** Network Truth Repository - Wireline Repository - Node

*Figure 47 - Wireline Node Inventory*

A complete inventory of wireline nodes including NE details, location and hierarchy - routers and switches across the fixed-line estate.

**Columns typically include:** NE ID, NE Name, Site ID, NE Portion, Model, Node Type (e.g. Router / Switch), Manufacturer, NE Location.

#### 4.4.4.2 Hardware Report

**Navigation:** Network Truth Repository - Wireline Repository - Hardware

*Figure 48 - Wireline Hardware Report*

The wireline hardware inventory - the cards and modules within each fixed-line device.

**Columns typically include:** NE ID / Name, Site ID, Card / Module, Model, Serial.

#### 4.4.4.3 Port Report

**Navigation:** Network Truth Repository - Wireline Repository - Port

*Figure 49 - Wireline Port Report*

The wireline port inventory, listing the physical and logical ports per device.

**Columns typically include:** NE ID / Name, Port, type and status fields.

#### 4.4.4.4 Logical Inventory

*Figure 50 - Wireline Logical Inventory*

The deepest logical inventory in the platform - it can hold millions of records, so always apply a circle or column filter and use pagination before paging through it.

**Columns typically include:** NE ID / Name, logical interface / service identifiers and attributes.

#### 4.4.4.5 VLAN Report

**Navigation:** Network Truth Repository - Wireline Repository - VLAN

*Figure 51 - Wireline VLAN Report*

The wireline VLAN inventory, mapping VLANs across fixed-line nodes.

**Columns typically include:** NE ID / Name, VLAN ID and related fields.

#### 4.4.4.6 Link Inventory

**Navigation:** Network Truth Repository - Wireline Repository - Link

*Figure 52 - Wireline Link Inventory*

The wireline link inventory, capturing the links between fixed-line nodes.

**Columns typically include:** NE ID / Name, Link, endpoint and capacity fields.

**Note: Inventory grids honour your active Circle / Vendor filters and your column choices when you export. For very large reports - especially Wireline Logical and the RAN cell reports - filter first, then export the slice you need. In practice. An operations analyst opens the BTS report, filters to their circle, sorts by Site Source to find nodes with incomplete location data, and exports the list for field verification - all in a couple of minutes.**

## 4.5 AI Insights Engine — Inference Reports

**Navigation:** Left sidebar - AI Insights Engine - RAN Inference Intelligence, then Site, Node or Cell Inference.

The AI Insights Engine is NETIQ's intelligence layer. Explain able AI works only on your own network data to surface anomalies and recommendations for sites, nodes and cells, each with a confidence and a plain-language remark - turning raw inventory, daily change and audit results into proactive, audi table actions. The reports open as "AI Inference Reports - AI-powered site, node & cell predictions".

#### 4.5.1 Site Inference

**Navigation:** AI Insights Engine - RAN Inference Intelligence - Site Inference

*Figure 53 - AI Inference Reports - Site Inference*

Predicts the correct Site ID for each record and flags anomalies, with a remark explaining the verdict (for example "Site ID correct - no issue"). Where raw dumps leave a site unidentified,

this proposes the most likely Site ID, improving completeness and lifting the stitch percentage on the topology canvas.

**Columns typically include:** Circle, Site ID (Predicted), Node Name, Cell Name, Remark, Vendor, Node Circle, EMS IP.

#### 4.5.2 Node Inference

*Figure 54 - AI Inference Reports - Node Inference*

Infers node-level relationships and attributes that the raw data leaves silent, each with a confidence and a remark, so node records are completed rather than left partial.

**Columns typically include:** Circle, Node identity (predicted / inferred), Node Name, Remark, Vendor, EMS IP.

#### 4.5.3 Cell Inference

**Navigation:** AI Insights Engine - RAN Inference Intelligence - Cell Inference

*Figure 55 - AI Inference Reports - Cell Inference*

Infers cell-level relationships and attributes, completing the cell picture where discovery is incomplete.

**Columns typically include:** Circle, Cell identity (predicted / inferred), Cell Name, Remark, Vendor, EMS IP.

**In practice.** _Each inference is explain able - you can see what was measured versus what was intelligently derived - so the output is audi table rather than a black box._

## 4.6 Decommission Ledger

**Navigation:** Left sidebar - Decommission Ledger, then expand RAN Decommission Log or Transport Decommission Log and choose the entity.

The Decommission Ledger is a complete, traceable log of retired, deleted and decommissioned assets across both RAN and Transport. Use it for configuration sanity checks, clean-up verification and a fully audi table history of what left the network, and when. Entities that disappear from a dump (the "Deleted" count on the dashboards) land here so history is preserved. A date-range control (All Time, with a Days option) scopes the ledger to a chosen window.

### 4.6.1 RAN Decommission Log

#### 4.6.1.1 NMS Inventory

**Navigation:** Decommission Ledger - RAN Decommission Log - NMS Inventory

*Figure 56 - RAN Decommission Log - NMS Inventory*

Tracks decommissioned network-management systems, showing how the data footprint changed when an entity was removed - the current, previous and delta dump sizes per circle and vendor.

**Columns typically include:** Circle, Vendor, EMS IP, EMS Name, Current Dump Size (MB), Previous Dump Size (MB), Delta Dump Size (MB).

#### 4.6.1.2 Site Inventory

**Navigation:** Decommission Ledger - RAN Decommission Log - Site Inventory

*Figure 57 - RAN Decommission Log - Site Inventory*

Records decommissioned sites, with their source, location and supported technology, so a site tear-down can be reconciled against what actually left the live inventory.

**Columns typically include:** Circle, Site ID, Site Source, Latitude, Longitude, Location Source, Node Type, Supported Technology.

#### 4.6.1.3 Node Inventory

**Navigation:** Decommission Ledger - RAN Decommission Log - Node Inventory

*Figure 58 - RAN Decommission Log - Node Inventory*

Records decommissioned nodes, so you can confirm every planned node has left the live inventory and keep an export able record for the change ticket.

**Columns typically include:** Circle, Node ID, Node Name, Site ID, Node Type and location fields.

#### 4.6.1.4 Cell Inventory

**Navigation:** Decommission Ledger - RAN Decommission Log - Cell Inventory

*Figure 59 - RAN Decommission Log - Cell Inventory*

Records decommissioned cells across technologies, with the cell identity and its parent node.

**Columns typically include:** Circle, Node ID, Cell ID, Cell Name, Site ID and cell attributes.

#### 4.6.1.5 Hardware Inventory

**Navigation:** Decommission Ledger - RAN Decommission Log - Hardware Inventory

*Figure 60 - RAN Decommission Log - Hardware Inventory*

Records decommissioned hardware, with the board / module identity and serial, for asset reconciliation.

**Columns typically include:** Circle, Node ID / Name, Board / Module, Serial, Site ID.

### 4.6.2 Transport Decommission Log

#### 4.6.2.1 Transport Decommission Log

**Navigation:** Decommission Ledger - Transport Decommission Log (NMS / Site / Node / Hardware)

*Figure 61 - Transport Decommission Log*

Applies the same audi table history to the transmission domain, recording decommissioned transport NMS, sites, nodes and hardware. Tabs switch between the transport entities; the same date-range control scopes the window.

**Columns typically include:** Circle, entity identity, Site / Node detail and dump-size or attribute fields (varies by tab).

### 4.6.3 Using the Date Range

Use the date-range control (All Time, with a Days option) to answer questions such as "what was decommissioned this week?" or to reconcile a planned tear-down against what actually left the inventory. Where a view shows "No data found", widen the date range or clear the column filters.

**In practice.** _After a site tear-down, an auditor opens the RAN Node Inventory in the ledger, sets the date range to the tear-down week, and confirms every planned node has left the live inventory - with an export able record for the change ticket._

# 5 Reports & Analytics

Every inventory and audit report in NETIQ can be exported for offline analysis, reporting and feeding downstream or automation systems. Every export mirrors exactly what is on screen and honours your active filters.

## 5.1 Exporting

1. Open any report and apply the filters and column choices you want.

2. Click Export and choose the format (CSV or Excel).

3. The file downloads with exactly the rows and columns currently in view; exports are read-only.

**Note:** Because exports honour active filters, scope the report first - by circle, vendor or column filter - to avoid exporting the entire estate when you only need a slice.

## 5.2 Service Stitching Report

**Navigation:** Left sidebar - Service Path Explorer Canvas - Report tab (next to Overview).

The Service Stitching Report lists every hop of every stitched service, from the RAN node to the Core, in A-End / Z-End format. Filter by circle, site, state or confidence, then export. Each service produces one row per hop (SEQ NO 1…n).

|**Column group**|**Columns**|**What it tells you**|
|---|---|---|
|**Service**|SERVICE ID, SITE ID, 4G / 5G, PLANE, IP ADDRESS, GATEWAY IP, VLAN, IP (CORE)|Which RAN service the row belongs to.|
|**Hop**|SEQ NO, TYPE|Position and type of the hop (Internal, MW radio link, L2 circuit, L3 circuit).|
|**A-End / Z-End**|SITE ID, LATITUDE, LONGITUDE, DOMAIN, NODE ID, NODE NAME, INTERFACE, VLAN|The two ends of the hop and their locations.|
|**Link**|LINK ID|Connection name (TXN Link ID), with the port type embedded.|
|**Circuits & POPs**|CIRCUIT LABEL (L2), CIRCUIT LABEL (L3), SITE ID (L2), SITE ID (L3)|Access POP and AGW sites and their circuit labels.|
|**Result**|STATUS, SCORE, FLAG, REMARKS / AUDIT FLAG|Stitch state, confidence, AI suggestion flag and audit remarks.|

**Tip:** Sort by SCORE ascending to work the weakest services first; filter FLAG = Y to review AI-suggested links before accepting them.

## 5.3 Stitching AI Audit Report

**Navigation:** Service Path Explorer Canvas - select a site - AUDIT, or Report tab - filter STATUS = Partial / Unresolved.

For each Partial or Unresolved service, the AI audit report shows the gap type, the condition applied (CoLoco POP, Default L2, planning and inventory matched, planning only, or geobased), the evidence used, the suggested link, the distance and priority band for geo cases, the confidence and the remark text.

## 5.4 AI Intelligence Dashboard Reports

Every AI Intelligence dashboard (Section 4.1.6) drills from a tile, bar or donut segment into a filtered grid that can be exported like any other report.

|**Dashboard**|**Drill-down report contains**|**Typical use**|
|---|---|---|
|**Degraded Link Audit**|Link ID, sites, signal class, health class|Field ticket list for degraded hops.|
|**Frequency Deviation**|Planned vs configured frequency, channel spacing, modulation, deviation category|Correct live configuration or update planning.|
|**Missing Parameter Prediction**|Record, missing attribute(s), predicted value|Fix CM data at source.|
|**Duplicate Node & Cell Resolution**|Duplicate group, resolution outcome, predicted correct identifier|Clean-up and manual validation list.|
|**Baseline Parameter Audit**|Cell, parameter, configured vs baseline value|Parameter correction work order.|
|**Cell-to-RU Mapping Suggestion**|Cell, mapped hardware, suggested RRU, confidence|Complete hardware mapping.|
|**5G Upgrade Readiness**|Site, readiness class, hardware status|5G rollout planning.|
|**GPS Suggestion**|Site, suggested latitude / longitude, source report|Update site coordinates.|

## 5.5 Report Cross-Reference to the Design Documents

The table below links each user-facing report to its design definition so that the three NETIQ documents stay aligned.

|**User Manual v3.5**|**Solution Document v3.3**|**Technical Solution Document v1.2**|
|---|---|---|
|**§4.1.1 RAN Dashboard (incl. §4.1.1.9 Change Tracking)**|§18.1 RAN Dashboard; §18.6 Node & Cell Change Tracking|§5.5 Network Intelligence View; §5.8.10|
|**§4.1.3 / §4.1.4 Txn dashboards, Planned vs Configured**|§18.2 MW Dashboard; §17.8 Planned vs Configured|§5.5; §5.4 Audit Rule Catalogue|
|**§4.1.6 AI Intelligence (BETA)**|§18.5 AI Intelligence - AI/ML Audit Dashboards|§5.8 AI/ML Audit Analytics|
|**§4.2 Service Path Explorer; §4.2.6-4.2.7**|§9.10 Service Stitching; §18.4 Stitching Dashboard|§5.6 Stitching Design; §5.7.6|
|**§5.2 Service Stitching Report**|§15.9 Service Stitching Output Report|§5.7 Reporting|
|**§5.3 Stitching AI Audit Report**|§9.10.15 AI Audit Engine; §15.9.5|§5.6.15; §5.7.5|
|**§4.5 AI Insights Engine**|§9.9 AI Inference|§5.4 Algorithm 6; §5.5|

# 6 User Profile & Settings

This section covers the account and personal settings that every user can manage for themselves. System-wide configuration and the management of other users' accounts are handled separately by administrators (see Administration Guide).

# 7 Notifications & Alerts

# 8 Troubleshooting

## 8.2 Error Messages

Most messages NETIQ shows are self-explanatory, but the table below lists the ones you are most likely to meet, what they mean and what to do. If a message persists after the suggested step, note its exact wording and the screen you were on and pass it to support (see Support & Contact Information).

|**Message**|**Meaning & what to do**|
|---|---|
|**No data for the selected filters**|The combination of filters returns nothing — often too narrow a date range, circle or technology. Widen or clear the filters and try again.|
|**Access denied / not authorised**|Your role does not include the dashboard, repository or action you tried to open. This is expected if it is outside your scope; if you believe you should have access, ask your administrator.|
|**Export failed / download blocked**|The export could not complete, or the browser blocked the download. Retry; if it recurs, check the browser's pop-up and download settings (see Browser Issues).|
|**Unable to load / something went wrong**|A transient loading problem. Refresh the page; if it continues, clear the browser cache or sign out and back in, then report it if it persists.|

## 8.3 Browser Issues

Because NETIQ runs entirely in the browser, many display problems are browser-related rather than faults in the platform. Before escalating, work through the following:

**Use a supported browser.** Confirm you are on a current version of Chrome, Edge or Firefox (see System Requirements). Internet Explorer is not supported.

**Refresh and clear the cache.** A hard refresh, or clearing cached files, resolves most stale page and partial-render issues after an update.

**Allow pop-ups and downloads.** Exports open or download files; if nothing happens when you export, allow pop-ups and downloads for the NETIQ site in your browser settings.

**Check zoom and resolution.** Very high browser zoom or a low screen resolution can clip dashboards and the Service Path Explorer canvas; reset zoom to 100% and use at least the recommended resolution.

**Disable conflicting extensions.** Ad-blockers or script-blocking extensions occasionally interfere with dashboards — try NETIQ with extensions disabled, or in a private/incognito window, to confirm.

# 9 FAQs

#### Q1. How fresh is the data?

It reflects the last scheduled collection cycle; check the last-updated indicator in the report footer.

#### Q2. Why can I only see some circles?

Your role scopes you to specific circles through RBAC.

#### Q3. How do I scope a report to my circle?

Set the Circle on the command bar, or open Filters in the report and apply your circle (and optionally a vendor).

**Q4. How do I find one specific node or serial number?**

Use the column filter / search, or the Advanced query builder.

#### Q5. Do my filters carry between reports?

Yes - Circle / Vendor filters are sticky for the session until you Reset All. Column filters apply to the single report.

#### Q6. How do I export data?

Click Export and choose Excel or CSV; the export honours your active filters and is read-only.

#### Q7. What do Validation, Duplicate and Mapping mean?

The three audit families: completeness / correctness, uniqueness, and relationship / rule checks.

#### Q8. Why does a finding remain after I fixed the data?

The corrected CM dump has not been ingested yet; it clears on the next cycle.

#### Q9. What is service stitching?

Linking elements across domains into an end-to-end path anchored to physical sites.

#### Q10. What does Stitch % mean?

The share of sites whose end-to-end path was fully resolved.

#### Q11. What is the AI Insights Engine for?

To infer relationships not stated in the raw data, with a stated confidence, improving completeness and stitching.

#### Q12. What is a Ghost node?

A node discovered without a complete expected profile, flagged for investigation.

#### Q13. What is Planned-vs-Config?

A comparison of designed parameters against the live configuration.

#### Q14. What happens to deleted / aged-out elements?

They move to the Decommission Ledger so history is preserved.

#### Q15. How long is data retained?

Per the configured retention policy (for example 180 days); administrators set this.

#### Q16. Can two people share one login?

No - each user should have their own account so actions are attributed correctly.

#### Q17. How do I get my access changed?

Contact an Admin / Super Admin; access is managed centrally.

#### Q18. Where do I see the most critical issues first?

On the dashboard Audit Insights / anomaly cards, ordered by impact, or via the "Critical anomalies" Catchy Search shortcut.

#### Q19. What is the difference between RAN and Txn?

RAN is the radio-access context (sites, nodes, cells); Txn is the transmission context (microwave, UBR and fibre backhaul).

#### Q20. Who do I contact for a problem this manual does not cover?

Your NETIQ administrator, who can escalate to the Avendum support team.

# 10 Support & Contact Information

If this manual and the in-product guidance do not resolve your question, use the channels below.

## 10.3 System Status

If NETIQ is slow or unreachable for everyone (not just you), it may be undergoing scheduled maintenance or an outage. Check any status page or maintenance notice your organisation publishes, and confirm with your administrator before logging a defect. Planned maintenance windows and data-refresh schedules are normally communicated by the administrator (see Administration Guide, Data Refresh & Retention).

## 10.4 Training Resources

New users can get up to speed quickly through the guided Platform Tour inside the application; this user manual, which can be read end-to-end or by role; and any role-based quick-start guides or onboarding sessions provided by Avendum. Ask your administrator what training material and sessions are available for your deployment.

# 11 Glossary

|**Term**|**Definition**|
|---|---|
|**NETIQ**|Network Intelligence & Quality - the platform this manual covers.|
|**NMS / EMS**|Network / Element Management System - the per-vendor sources NETIQ ingests.|
|**CM dump**|Configuration-Management export - the raw data each cycle collects.|
|**KPI**|Key Performance Indicator - a headline metric such as a discovery count or health %.|
|**Audit**|Automated checking of data quality and compliance against rules.|
|**Inventory / Truth Repository**|The normalised, audited record of all discovered network elements.|
|**RAN**|Radio Access Network - 2G / 4G / 5G access nodes and cells.|
|**MW / UBR**|Microwave / Ultra-Broadband Radio transport links.|
|**Transport / FTTH / Wireline**|Backhaul, fibre-access and fixed-line domains.|
|**Core**|The core network (roadmap domain for stitching).|
|**Stitching / Stitch %**|Linking elements end to end; the share of sites fully resolved.|
|**Service Path Explorer**|The interactive topology canvas where stitching is visualised.|
|**Site / Node / Cell**|A physical location; a network element; a radio cell it carries.|
|**BTS / eNodeB / gNodeB**|2G / 4G / 5G base stations.|
|**SRAN**|Single RAN - a combined multi-technology radio node.|
|**Ghost node**|A node discovered without a complete expected profile.|

|**Term RU / RRU**|**Definition** (Remote) Radio Unit serving cells.|
|---|---|
|**CGI / TAC / LAC**|Cell Global Identity; Tracking / Location Area Codes.|
|**EARFCN**|The carrier frequency channel number for an LTE cell.|
|**FDD / TDD**|Frequency / Time Division Duplexing.|
|**BOQ**|Bill of Quantity - a consolidated count of discovered assets.|
|**Planned-vs-Config**|Designed versus actually configured parameters.|
|**RBAC**|Role-Based Access Control.|
|**AI Inference**|Reasoned relationships proposed where raw data is silent, with a confidence.|
|**Decommission Ledger**|The audi table log of elements that have left the live inventory.|
|**AI Intelligence (BETA)**|Network Intelligence View entry holding the AI/ML audit dashboards.|
|**Smart Filter**|The AI command palette (Catchy Search) with context-aware Quick Ideas and Smart Shortcuts.|
|**Suggested (stitch state)**|An AI-inferred service path awaiting confirmation (score 30-69).|
|**Confidence score**|A 0-100 score of how well a stitched service path is evidenced.|
|**L2 / Access POP**|The first Wireline node on a service path carrying the RAN VLAN.|
|**AGW (L3)**|Aggregation Gateway - the Wireline node configured with the RAN gateway IP.|
|**Default_AP / Default_AGW**|Placeholder Access POP / AGW shown when none can be identified.|
|**Service Instance Identifier**|The identifier of one stitched RAN IP service shown in the service panel.|
|**Deployment Compliance**|Planned links deployed and matched, as a share of all planned links.|
|**Change tracking**|Comparison of each node / cell with the previous cycle for Technology, ID and Name changes.|

# 12 Appendices

## 12.1 Figure Index

Every numbered figure in this manual, with its screen and the exact click-path. The interactive Platform Tour screenshots in Section 9 are labelled by tour step rather than figure number.

|**Figure**|**Screen**|**Navigation Path**|
|---|---|---|
|**Fig 1**|NetIQ NMS Login|http://<server-ip>:8095/login|
|**Fig 2**|Catchy Search palette|Top command bar - search box|
|**Fig 3**|Radio (RAN) Dashboard|Network Intelligence View - Radio Intelligence (Hub = RAN)|
|**Fig 4**|Transmission (Txn) Dashboard|Network Intelligence View - Hub = Txn, Type = ALL / MW / UBR|
|**Fig 5**|Planned vs Configured Analysis|Txn dashboard - Planned vs Configured Analysis|
|**Fig 6**|Service Path Explorer Canvas|Sidebar - Service Path Explorer Canvas|
|**Fig 7-11**|Configuration Validator audits|Network Health Scorecard - RAN - Configuration Validator (Missing Field, GPS, Hardware, Site ID, IP)|
|**Fig 12-17**|Duplicate Detector audits|Network Health Scorecard - RAN - Duplicate Detector (Node, 4G, 5G, 2G, IP, Equipment)|
|**Fig 18-19**|Mapping Compliance audits|Network Health Scorecard - RAN - Mapping Compliance Audit (Cell-to-RU, Mapping Rule)|
|**Fig 20**|Transport Audit Suite|Network Health Scorecard - Transport Audit Suite|
|**Fig 21-33**|RAN Repository reports|Network Truth Repository - RAN Repository (Node tabs, Cell tabs, Hardware, Cabinet, IP)|
|**Fig 34-42**|TXN Repository reports|Network Truth Repository - TXN Repository (Site, Node, Hardware, Port, MW / UBR Link, IP, VLAN, Planned vs Config)|
|**Fig 43-46**|FTTH Repository reports|Network Truth Repository - FTTH Repository (Node, Hardware, Link, Port)|
|**Fig 47-52**|Wireline Repository reports|Network Truth Repository - Wireline Repository (Node, Hardware, Port, Logical, VLAN, Link)|
|**Fig 53-55**|AI Inference reports|AI Insights Engine - RAN Inference Intelligence (Site, Node, Cell)|
|**Fig 56-61**|Decommission Ledger|Decommission Ledger - RAN (NMS, Site, Node, Cell, Hardware) & Transport|
|**Fig 62**|Intelligence sidebar (collapsed / expanded)|Left sidebar - Network Intelligence View|
|**Fig 63**|NETIQ landing page|Sign in (Hub = RAN)|
|**Fig 64**|AI search bar|Top command bar - search box|

|**Figure**|**Screen**|**Navigation Path**|
|---|---|---|
|**Fig 65**|Smart Filter - stitching|Service Path Explorer Canvas - search box|
|**Fig 66**|Node & Cell Change Tracking|RAN Dashboard - element cards|
|**Fig 67**|Transmission Audit Insights|Hub = Txn - Audit Insights|
|**Fig 68-69**|Planned vs Deployed; Configuration Validation|Hub = Txn - Planned vs Configured Analysis|
|**Fig 70-77**|AI Intelligence dashboards|Network Intelligence View - AI Intelligence (BETA)|
|**Fig 78-81**|Stitching KPI strip, Map View, site service panel|Sidebar - Service Path Explorer Canvas|
|**Fig 82**|Animated Service Path View|Service Path Explorer - site - PATH|

## 12.2 Complete Screen & Report Catalogue

Every screen and report in the tool, grouped by module, with its path and a summary of what is on it.

**Access & global tools**

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
|**NetIQ NMS Login**|http://<server-ip>:8095/login|Username, password, Sign In; system-online status and trust badges.|
|**Catchy Search palette**|Top command bar - search box|Plain-language Quick Ideas and one-click Smart Shortcuts that deep-link to pre-filtered audit / inventory reports.|
|**Platform Tour**|Sidebar (bottom) - Platform Tour|63-step interactive guided walk through with Next / Back / Auto Play / Skip.|
|**Dashboard Filter panel**|Any dashboard - funnel icon|Circle and Vendor scoping, Apply / Reset, applied-filter chips.|

**Network Intelligence View (dashboards)**

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
|**Radio (RAN) Dashboard**|Network Intelligence View - Radio Intelligence (Hub = RAN)|Discovery KPI strip (NMS, Site, Node, Cell, Hardware), Health Overview donut, Audit Insights, AI Inference, Network Audit Overview chart, Network IP Audit (2G / 4G / 5G planes), Node & Cell Distribution, element health cards.|

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
|**Transport / Microwave / UBR Dashboards**|Hub = Txn, Type = ALL / MW / UBR|Txn discovery KPIs, health overview, Txn audit insights, vendor-wise node distribution, IP-version donut, capacity & hop-type charts.|
|**Planned vs Configured Analysis**|Txn dashboard - scroll down|Deployment KPIs, planned-link status gauges, capacity matching by circle, configuration validation (frequency / channel / modulation / hop type).|
|**Discovery Metrics drill-down**|Click any dashboard KPI card|Total, New, Updated and Deleted counts for that entity, with the change since the last cycle.|
|**AI Intelligence (BETA)**|Network Intelligence View - AI Intelligence (BETA)|Eight AI/ML audit dashboards: Degraded Link, Frequency Deviation, Missing Parameter Prediction, Duplicate Resolution, Baseline, Cell- to-RU Suggestion, 5G Upgrade Readiness, GPS Suggestion|
|**Node & Cell Change Tracking**|RAN Dashboard - element cards|Technology / ID / Name changes vs previous cycle per node type and for 2G cells|

#### Service Path Explorer Canvas (topology)

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
|**Topology / Stitching canvas**|Sidebar - Service Path Explorer Canvas|BOQ cards, Overview / Report tabs, Map & Topology canvas with legend, India Map, topology search, Filters Intelligence (tree / grid), site-detail panel, Stitching Site Statistics, AI Inferred Status.|
|**Stitching Map View & service panel**|Service Path Explorer Canvas - Overview|KPI strip incl. Suggested; circle pins; chain hops; Map View Details; PATH / AUDIT; State; Confidence|
|**Animated Service Path View**|Service Path Explorer - site - PATH|RAN → Transport → Access → Aggregation → Core lanes with AI- inferred badges|
|**Service Stitching Report**|Service Path Explorer Canvas - Report|Hop-by-hop A-End / Z-End rows, circuits, status, score, flag, remarks|

**Network Health Scorecard (audits)**

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
|**Missing Field Detector**|RAN - Configuration Validator - Missing Field Detector|Circle, Entity ID / Name, Report Name, Site ID, Missing Attribute, Missing Class, Remark.|
|**GPS Accuracy Audit**|RAN - Configuration Validator - GPS Accuracy Audit|Circle, Node Name, Site ID, Latitude, Longitude, Status, Node Type, EMS IP / Name.|
|**Hardware Health Check**|RAN - Configuration Validator - Hardware Health Check|Circle, Node ID, HW Boards Present, Missing Info, Status, Site ID, Node Type.|
|**Site ID Integrity Check**|RAN - Configuration Validator - Site ID Integrity Check|Circle, Node ID / Name, Cell Site ID, Supported Technology, Status, Latitude.|
|**IP Address Validator**|RAN - Configuration Validator - IP Address Validator|Circle, Site ID, Node ID / Name, Subnet Mask, Gateway IP, VLAN ID.|
|**Duplicate Node Audit**|RAN - Duplicate Detector - Duplicate Node Audit|Circle, Node ID / Name, Attribute, Duplicate Value, Count, Site ID, Node Type, EMS IP.|
|**4G / 5G / 2G Duplicate Cell Audit**|RAN - Duplicate Detector - respective tab|Circle, Node / Cell ID, Cell Name, Attribute, Duplicate Value, Count, Site ID, EMS IP.|
|**Duplicate IP Finder**|RAN - Duplicate Detector - Duplicate IP Finder|Circle, Node ID / Name, IP Address, Site ID, Count, EMS IP / Name.|
|**Duplicate Equipment Audit**|RAN - Duplicate Detector - Duplicate Equipment Audit|Circle, Node ID / Name, Site ID, Board Name, Count, EMS IP / Name.|
|**Cell-to-RU Link Audit**|RAN - Mapping Compliance Audit - Cell-to-RU Link Audit|Circle, Node ID / Name, Cell ID / Name, Site ID, Node Type, RU Name, RU Serial.|
|**Mapping Rule Checker**|RAN - Mapping Compliance Audit - Mapping Rule Checker|Circle, BSC / Node ID, Node Type, Compliance Status, Remarks.|
|**Transport Audit Suite**|Network Health Scorecard - Transport Audit Suite|MW / UBR node and hardware validation, duplicate detection and MW / UBR link audits.|

#### Network Truth Repository (inventory)

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
||RAN Repository - Node (All /|Circle, Node ID / Name, Site ID, Site|
|**RAN Node Reports**|BTS / eNodeB / gNodeB / SRAN / Ghost)|Source, Latitude, Longitude, Location Source, Cabinet.|
|**RAN Cell Reports**|RAN Repository - Cell (2G / 4G / 5G)|Circle, Cell ID / Name, parent Node, Site ID and cell / frequency attributes.|

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
|**RAN Hardware / Cabinet**|RAN Repository - Hardware (Board / Cabinet)|Boards, models, serials and cabinet layout.|
|**RAN IP Data**|RAN Repository - IP Data (All / Core)|RAN and core / network IP inventory.|
|**Transport Site / Node**|TXN Repository - Site / Node|Transmission sites and nodes with location and hierarchy.|
|**Transport Hardware / Port**|TXN Repository - Hardware (Board / Port)|Microwave / transport hardware and ports with models and serials.|
|**MW / UBR Link Report**|TXN Repository - Link - MW / UBR Link Report|Link ID / Name, endpoint equipment models, vendor, Site 1 and Site 2.|
|**Transport IP / VLAN**|TXN Repository - IP Data / VLAN|Transmission IP and VLAN inventory.|
|**Planned Vs Config**|TXN Repository - Planned Vs Config|Planned-versus-configured link comparison records.|
|**FTTH (Node / Hardware / Link / Port)**|FTTH Repository - respective branch|NE ID / Name, FTTH ID, OLT, Site ID, Location, Type, Model, Manufacturer; plus hardware, link and port.|
|**Wireline (Node / Hardware / Port / Logical / VLAN / Link)**|Wireline Repository - respective branch|NE ID / Name, Site ID, Portion, Model, Node Type, Manufacturer, Location; Logical is the deepest inventory.|

#### AI Insights Engine & Decommission Ledger

|**Screen / Report**|**Path to reach it**|**What is available on the screen**|
|---|---|---|
|**Site / Node / Cell Inference**|AI Insights Engine - RAN Inference Intelligence - respective tab|Circle, predicted identifier, Node / Cell Name, Remark, Vendor, Node Circle, EMS IP - each inference explain able.|
|**RAN Decommission Log**|Decommission Ledger - RAN Decommission Log - NMS / Site / Node / Cell / Hardware|Circle, Vendor, EMS IP / Name, Current / Previous / Delta dump size (MB) and entity attributes; date-range filter.|
|**Transport Decommission Log**|Decommission Ledger - Transport Decommission Log|Decommissioned transport NMS, sites, nodes and hardware, with the same audi table history.|

## 12.3 Naming Conventions

|**Element**|**Convention / Note**|
|---|---|
|**Circle**|Standard telecom circle names; drives RBAC and filtering.|
|**Node ID**|Vendor element identifier (MRBTS / eNBID / gNBID / BTS ID).|

|**Element**|**Convention / Note**|
|---|---|
|**Cell ID / CGI**|Per-node cell identifier; CGI = MCC-MNC-TAC/LAC-CI.|
|**Serial Number**|Vendor hardware serial; audited for duplicates / gaps.|
|**Site ID**|Stitching output anchoring elements to a physical site.|

## 12.4 Abbreviations

|**Abbreviation NETIQ**|**Expansion** Network Intelligence & Quality|
|---|---|
|**NMS / EMS**|Network / Element Management System|
|**CM**|Configuration Management|
|**RAN**|Radio Access Network|
|**MW**|Microwave|
|**UBR**|Ultra-Broadband Radio|
|**FTTH**|Fibre To The Home|
|**RBAC**|Role-Based Access Control|
|**KPI**|Key Performance Indicator|
|**OSS**|Operations Support System|
|**BOQ**|Bill of Quantity|
|**CGI**|Cell Global Identity|
|**EARFCN**|E-UTRA Absolute Radio Frequency Channel Number|
|**TAC / LAC**|Tracking / Location Area Code|
|**FDD / TDD**|Frequency / Time Division Duplex|
|**RU / RRU**|(Remote) Radio Unit|
|**AI**|Artificial Intelligence|
|**UAT**|User Acceptance Testing|
|**SPOC**|Single Point of Contact|
|**Note: This edition documents every screen in the current tool with its own screenshot and description. Deployment-specific items - the production URL, circle / vendor lists, refresh cadence,**||

|**Abbreviation**||**Expansion**|
|---|---|---|
|**retention window and approver names - should be confirmed against your deployment before customer sign-off.**|||
|**AGW**|A g g r e g a t i o n G a t e w a|Network Intelligence & Quality|
||y||
||P o i||
||n t||
|**POP**|o f P r e |Network Intelligence & Quality|
||s||
||e n||
||c||
||e||
||A r||
||t||
|**AI/ML**|i f i c i a|Network Intelligence & Quality|

|**Abbreviation**|**Expansion** l I n t e l l i g e n c e / M a c h i|
|---|---|
||n e L|
||e a r n i n |
||g|
||S e |
||r|
||v i|
||c e |
||(|
||s |
|**SVC**|t i t c Network Intelligence & Quality|
||h|
||e d |
||R |
||A |
||N I|

|**Abbreviation**|**Expansion**|
|---|---|
||P|
||s|
||e|
||r v i|
||c|
||e |
||)|
||V i|
||r|
||t|
||u|
||a l|
||L|
||o|
||c|
||a |
|**VLAN**|l A Network Intelligence & Quality|
||r|
||e|
||a|
||N|
||e|
||t|
||w|
||o|
||r k|

## 12.5 Keyboard Shortcuts

NETIQ is primarily mouse-driven, but a few shortcuts speed up everyday navigation. Availability can vary with browser and deployment; where a shortcut does not respond, the same action is always available from the on-screen controls.

|**Shortcut**|**Action**|
|---|---|
|**Open Catchy Search**|Opens the command palette to jump to any dashboard, report or action by typing (the in-app hint shows the exact key for your build).|
|**Esc**|Closes the open dialog, panel or search palette.|
|**F5 / Ctrl+R**|Reloads the current screen — useful after a data refresh or a stale page.|
|**Ctrl+F**|Uses the browser find to search text within the current grid or page.|

|**Shortcut**|**Action**|
|---|---|
|**Ctrl + / Ctrl -**|Adjusts browser zoom; reset to 100% if dashboards appear clipped.|

For moving between feature areas, Catchy Search is usually faster than menu navigation — see Catchy Search, The Command Palette.

## 12.6 Open Questions & Feedback

This manual is maintained alongside the NETIQ platform and is expected to evolve. Use this section to track items that are still open and to tell us how to improve the document.

**Open items.** Record here any features awaiting documentation, screens pending a refreshed screenshot, or deployment-specific details still to be confirmed — for example final support contacts and any optional modules enabled for your organisation.

**Open items (v3.5).** The AI Intelligence (BETA) dashboards in Section 4.1.6 are documented from demo screenshots; confirm the exact sub-menu names and drill-down columns against the GA build. Sample counts in Figures 62-82 are illustrative and will differ by circle and cycle.

**Giving feedback.** If you find something unclear, out of date or missing, note the section and page and send it to your NETIQ administrator or the Avendum documentation contact. Corrections and suggestions are recorded in the Document Revision History when the manual is updated.

