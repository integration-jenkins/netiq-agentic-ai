# Executive Summary

NETIQ - Network Intelligence & Quality - is an enterprise Audit, Inventory, Dashboarding and Analytics platform for telecom Network Management Systems. Modern operators run many overlapping, multi-vendor networks - 2G/4G/5G radio carried by microwave, ultra-broadband radio, fibre and wireline transport, then aggregated through IP into the core - where every vendor’s element manager holds only a partial, vendor-specific view of the truth. Reconciling those views manually is slow, error-prone and never complete.

NETIQ solves this by collecting configuration-management (CM) dumps from every domain, normalising them into a single common data model, auditing them against configurable rules, and stitching the result into one end-toend picture from a radio cell to the core. It does not replace existing systems; it sits above them and reconciles them, giving operations, NOC, audit, planning and administration teams a single, trustworthy source of network truth, accessed from one role-aware web console.

This Solution Document defines the objective, scope, architecture, functional and non-functional requirements, reporting and audit design, dashboards, governance and delivery approach for the NETIQ solution. It is the controlling design reference for implementation, testing and acceptance, and is complemented by the NETIQ User Manual & Operations Guide for day-to-day operation.

**Key outcomes:** Outcomes: a single reconciled inventory across all domains; continuous, automated data-quality and compliance auditing; role-aware dashboards and anomaly insight; end-to-end RAN-to-Core service stitching with a measurable stitch-quality score; and self-service reporting and export for every team.

# Definitions, Acronyms & Abbreviations

The following terms are used throughout this document.

|**Term**|**Definition**|
|---|---|
|**NETIQ**|Network Intelligence & Quality - the platform defined by this document.|
|**NMS / EMS**|Network / Element Management System - theper-vendor source systems.|
|**CM dump**|Configuration Management export - the raw data collected each cycle.|
|**RAN**|Radio Access Network - 2G/4G/5G access nodes and cells.|
|**MW / UBR**|Microwave / Ultra Broadband Radio transport links.|
|**Transport / FTTH / Wireline**|Backhaul,fibre-access and fixed-line domains.|
|**Core**|The core network (roadmap domain for end-to-end stitching).|
|**Stitching / Stitch %**|Linking elements end to end across domains;share of sites fully resolved.|
|**Site / Node / Cell**|A physical location; a network element; a radio cell it carries.|
|**BTS / eNodeB /gNodeB**|2G / 4G / 5G base stations.|
|**SRAN**|Single RAN - a combined multi-technology radio node.|
|**Ghost node**|A node discovered without a complete expected profile.|
|**RU / RRU**|(Remote) Radio Unit serving cells.|
|**CGI / TAC / LAC**|Cell Global Identity;Tracking/ Location Area Codes.|
|**FDD / TDD**|Frequency / Time Division Duplexing.|
|**Planned-vs-Config**|Designed parameters compared against the live configuration.|
|**RBAC**|Role-Based Access Control.|
|**AI Inference**|Reasoned relationships proposed where raw data is silent,with a stated accuracy.|
|**KPI / SLA**|Key Performance Indicator / Service Level Agreement.|
|**RPO / RTO**|RecoveryPoint / RecoveryTime Objective.|
|**POC / UAT**|Proof of Concept / User Acceptance Testing.|
|**L2 (Access POP)**|First Wireline node on a RAN service path that carries the RAN VLAN but not the RAN GatewayIP.|
|**AGW (L3 POP)**|Aggregation Gateway — the Wireline node whose WAN IP equals the RAN Gateway IP.|
|**VLAN Match %**|Common VLANs between a port VLAN trunk and the RAN VLAN group ÷ RAN VLAN group size × 100.|
|**TXN Link ID**|Connection name of a hop in the E2E stitching report, built per the internal / external link rules.|
|**IP Cloud**|Logical segment used when no physical Wireline TX link exists (L2 → AGW or AGW → Core).|
|**Default_AP / Default_AGW**|Placeholder L2 / L3 nodes created by the AI audit when no Access POP / AGW is identifiable.|
|**CoLoco_AP / CoLoco_AGW**|Access POP / AGW Wireline node co-located at the RAN site.|
|**Confidence Score**|Composite 0–100 score of a stitched service; drives Stitched / Partial / Suggested / Unresolved status.|
|**AI Intelligence(BETA)**|Network Intelligence View sub-module holding the AI/ML audit dashboards(§18.5).|
|**Smart Filter**|AI command palette (Catchy Search) mapping plain-language prompts to filtered reports (§18.7).|
|**Deployment Compliance**|Planned links deployed and matched ÷ total planned links × 100.|

# References & Related Documents

This Solution Document should be read together with the following related artefacts.

|**Reference**|**Description**|
|---|---|
|**NETIQ User Manual v3.5**|Companion document; screen-by-screen operating guide for end users. §4.1.6 (AI Intelligence), §4.2 (Service Path Explorer) and §5.2-§5.5 (reports and cross- reference) correspond to §18.5, §9.10 / §18.4 and §15.9 here.|
|**FRD - RAN(Section 13)**|Functional requirements for the RAN domain,within this document.|
|**FRD - MW / UBR (Section 14)**|Functional requirements for microwave and UBR domains.|
|**Reporting Schema(Section 15)**|Field-level schema for all inventory and audit reports.|
|**Source NMS / EMS documentation**|Vendor element-manager export formats and field definitions.|
|**KPIs & Acceptance Criteria (Section** **19)**|Measurable acceptance targets for the solution.|
|**AI-Driven RAN Service Stitching** **Solution (updated 29-Sep-2026)**|Source design of the E2E stitching rules, AI audit and confidence scoring consolidated in §9.10, §15.9 and §18.4.|
|**NETIQ Technical Solution Document** **v1.2**|Technical design for development teams; §5.6-§5.7 mirror the stitching logic and reporting, §5.8 the AI/ML audit analytics of this document.|

# 1 Objective

The objective of this engagement is to develop NETIQ — an intelligent audit and automation platform targeting the Radio Access Network (RAN) and Microwave (MW) domains. The platform aims to address persistent data quality challenges within existing Network Management Systems (NMS) by providing a reliable, automated mechanism for network inventory validation, configuration auditing, and anomaly detection.

The core objectives of NETIQ are as follows:

- Detect RAN network inventory and configuration issues across all Circles.

- Automate parsing of RAN Configuration Management (CM) dumps from Ericsson, Nokia, Huawei, and Samsung.

- Audit site, node, and cell-level details for completeness and accuracy.

- Validate critical network parameters including PCI, TAC, EARFCN, Cell ID, and Node ID.

- Generate comprehensive audit reports for RAN in structured formats (Excel / CSV).

- Enable AI inference and audit-based anomaly insights to proactively identify configuration deviations and data gaps.

# 2 Problem Statement

The current Network Management System (NMS) infrastructure operates under the assumption of data accuracy. However, due to the absence of active audit mechanisms, numerous inconsistencies remain hidden within the RAN environment. These undetected anomalies lead to incorrect capacity projections, failed automation, and impaired operational decision-making. The key problem areas are described below.

## 2.1 Illusion of Accuracy in Different Domain NMS

OSS data is consumed without verification loops, creating a false sense of accuracy. The impact of this is manifested in wrong capacity projections and failed automation workflows. The recommended fix involves implementing rule-based auditing and anomaly insights derived directly from CM dumps.

## 2.2 Legacy / Ghost Elements

Decommissioned RAN nodes frequently remain active in the NMS, inflating resource counts and introducing errors into audit processes. NETIQ addresses this by identifying inactive elements through their absence in CM dumps.

## 2.3 Incorrect Site / Node Linkages

Incorrect parent/child mapping and erroneous cell links break network visibility and create challenges in fault isolation. NETIQ resolves this by implementing stitching logic derived from CM dump data.

## 2.4 Conflicting Data Sources

Multiple Excel sheets and vendor-specific files introduce data inconsistencies. NETIQ serves as a single source of truth by consolidating all data from CM dumps into a unified, validated inventory.

## 2.5 Lack of Deep Audit

Current NMS tools are built for operations and cannot cross-validate RAN topology. NETIQ provides a dedicated RAN audit engine with stitching logic and comprehensive validation rules to address this gap.

# 3 Solution Scope

The NETIQ platform spans the RAN, Microwave, UBR, Transport, FTTH and Wireline domains and operationalises the core capabilities of the platform. The scope is defined as follows:

## 3.1 In Scope

The NETIQ platform, as currently delivered, spans the full multi-domain telecom access and transport estate. The scope below reflects the present, live capabilities of the tool and is kept in sync with the NETIQ User Manual & Operations Guide, which documents every screen, report and dashboard referenced here.

### 3.1.1 Network Domains in Scope

|**Domain**|**Elements & reports covered**|**Status**|
|---|---|---|
|**RAN**|Nodes (BTS / eNodeB / gNodeB / SRAN / Ghost), Cells (2G / 4G / 5G), Hardware, Cabinet, IP data, Core IP.|Live|
|**Microwave(MW)**|MW nodes,links,hardware and IP;link-level parameters and anomalies.|Live|
|**UBR**|Ultra Broadband Radio links and link-level parameters.|Live|
|**Transport**|Sites, nodes, hardware, ports, links, IP data, VLANs and planned-vs- configured comparison.|Live|
|**FTTH**|Fibre nodes, hardware, links and ports.|Live|
|**Wireline**|Nodes,hardware, ports,logical inventory,VLANs and links.|Live|
|**Service Stitching**|End-to-end path resolution RAN - MW - UBR - FTTH - Wireline - Aggregation - IP - Core.|Live|

### 3.1.2 Technologies & Vendors

- **Technologies:** 2G / 4G / 5G radio (RAN); microwave and UBR transport; fibre access (FTTH); fixed-line (Wireline).

- **Vendors:** Multi-vendor across the estate - for example Ericsson, Nokia, Huawei, ZTE, Samsung (radio) and Ceragon (microwave). The exact vendor set per domain is confirmed per deployment.

### 3.1.3 Data Sources & Ingestion

- Daily Configuration Management (CM) dumps collected from each domain’s NMS / EMS are the primary input.

- Planning / reference files may be used for validation where available.

- Collection is scheduled per domain; dumps are parsed, normalised into a common model, validated and loaded via idempotent upsert (no duplication on re-ingestion).

### 3.1.4 Functional Capabilities

|**Capability area**|**In-scope functionality**|
|---|---|
|**Dashboards**|Domain dashboards (RAN, MW, UBR, Transport / ALL): discovery KPI strip (NMS / Site / Node / Cell / Hardware), NMS health gauge, Audit Insights, AI Inference card, Network Audit Overview, IP Audit gauges, node and cell distribution charts.|
|**Inventory**|Normalised, audited multi-domain inventory with source / site-source and insert / update provenance, across all element types and domains.|
|**Audit**|Validation, Duplicate and Mapping audit families across RAN and Transport, plus compliance checks (nomenclature, planned-vs-config, mandatory attributes).|

|**Capability area**|**In-scope functionality**|
|---|---|
|**Analytics & AI**|AI inference of Site / Node / Cell relationships with a stated accuracy split; trend, comparative and historical analysis from retained cycles.|
|**Topology & Stitching**|End-to-end service stitching with Total / Fully-stitched / Partial / Unresolved counts, stitch percentage and an India map view.|
|**Search & Filtering**|Sticky circle and vendor filters, per-column search and an Advanced multi-condition query builder,consistent across every report.|
|**Reporting & Exports**|Grid / Card / List views, column selection, Excel / CSV export honouring active filters, and a Deleted Reports view for aged-out elements.|
|**Administration**|User management, RBAC roles and circle / domain scope, scheduler, audit-rule and source configuration, and data-retention governance.|

### 3.1.5 Parameter-Level Validations

Parameter and data-quality validation remains a core in-scope capability, including (but not limited to): identifier and configuration checks (PCI, TAC, EARFCN, Cell ID, Node ID); GPS / coordinate validation; hardware and cabinet completeness; site-ID presence; IP correctness; and detection of missing, duplicate or inconsistent configurations across RAN, MW, UBR, Transport, FTTH and Wireline.

### 3.1.6 Tool-to-Document Coverage Matrix

The following matrix confirms that every live tool module is reflected in this Solution Document and in the companion User Manual, keeping all three in sync.

|**Tool module**|**Solution Document**|**User Manual**|
|---|---|---|
|**Login & Access / RBAC**|21 Access Roles; 19 Security & 33.3 Sign-off|7 Login & Security; 6 Roles|
|**Dashboards**|16 Dashboards;3.1.4|8 Dashboard Module|
|**Inventory (all domains)**|13 Reporting Schema; 3.1.1|12 Inventory Module|
|**Audit(RAN / Transport)**|14-15 Audit Reports;23.3|11 Audit Module|
|**Analytics & AI Inference**|16 Dashboards; 3.1.4|13 Analytics & AI Inference|
|**Topology & Stitching**|7.3 StitchingEngine;3.1.1|10 Topology& Service Stitching|
|**Search & Filtering**|3.1.4|9 Search & Filtering|
|**Reports & Exports**|13-16;24.2|14 Reports & Exports|
|**Administration**|20 Change Mgmt; 30 Operations|15 Administration Guide|

### 3.1.7 Platform Modules & In-Product Tools

The platform's user interface is organised into six named modules, complemented by two global in-product tools. The table below maps each productized module - as named in the companion NETIQ User Manual - to the functional layer and section that describe it in this document, so the two remain aligned. The underlying capabilities are unchanged; only the navigation labels differ.

|**Platform module (UI)**|**What it provides**|**Where it is** **described here**|
|---|---|---|
|**Network Intelligence View**|Real-time operational dashboards for Radio, Transport, Microwave and UBR - discovery KPI strip, NMS health gauge,|Section 18 Dashboards (18.1-18.2; 18.5 AI Intelligence;|

---|---|
||Audit Insights, AI Inference, Network Audit Overview, IP Audit and distribution charts.|18.6 Change Tracking); 3.1.4|
|**Service Path Explorer** **Canvas**|End-to-end topology and RAN-to-Core service stitching with Stitched / Partial / Suggested / Unresolved states, confidence score, stitch percentage, India map view, service panel and animated service path.|Sections 9.8 and 9.10 Service Stitching; 15.9 Output Report; 18.4 Stitching Dashboard;3.1.1|
|**Network Health Scorecard**|The audit module - the Validation, Duplicate and Mapping audit families across RAN and the Transport Audit Suite.|Sections 16-17 Audit Reports|
|**Network Truth Repository**|The normalised, single-source-of-truth inventory database sheets for nodes, cells, hardware, ports, links and IP across every domain.|Section 15 Reporting Schema; 3.1.1|
|**AI Insights Engine**|Explain able AI inference of Site, Node and Cell relationships and attributes, each with a confidence score and a plain-language remark.|Sections 9.9 and 18.2.2 (AI Inference); 18.5; 3.1.4|
|**Decommission Ledger**|A complete, audi table log of retired, deleted and decommissioned assets across RAN and Transport - the aged-out / Deleted records preserved for history.|Section 3.1.4 (Deleted Reports)|
||Sub-module of the Network Intelligence View with eight AI/ML audit dashboards||
|**AI Intelligence (BETA)**| (links, frequency, missing parameters, duplicates, baseline, Cell-to-RU, 5G readiness, GPS).|Section 18.5; 12|

**In-product tools.** In addition to the six modules above, NETIQ exposes two productized tools that aid discovery and onboarding, plus role-aware notifications:

- **Catchy Search -** a command palette in the top bar that turns plain-language questions into precise checks. It offers Quick Ideas (friendly aliases for technical audits) and one-click Smart Shortcuts that deep-link straight to the matching audit or inventory report, already filtered to the relevant records. In the current build it is labelled Smart Filter (BETA) - Powered by AI and offers stitching-specific prompts on the Service Path Explorer (§18.7).

- **Platform Tour -** a built-in, interactive guided walk through that highlights each control in turn and explains what it does, directly inside the live application - the quickest way for a new user to get oriented.

- **Notifications & Alerts -** role-aware notifications for audit findings, health / threshold breaches, AIinference insights, scheduled-report-ready events and data-refresh completion, delivered in-app and, where enabled, by e-mail digest.

- **In-product RBAC roles -** the live console exposes finer-grained roles - Super Admin, Admin, Operator, Auditor, NOC User and Read Only - which map onto the Admin / Hub Lead / Circle User governance tiers defined in the Access Roles section.

**Note:** This subsection aligns the productized module and tool names used in the NETIQ User Manual with the functional design in this document. It documents naming and navigation only - no change to scope, data model or audit logic is implied.

## 3.2 Out of Scope

The following are explicitly excluded from the current platform scope. Several are roadmap items addressed in later phases (see Section 33).

- Deep configuration audit of the Core Network (EPC / 5GC) - the core is referenced only as the stitching endpoint, not audited in detail.

- Dedicated IP / Router domain and optical / DWDM transport-layer deep audit.

- Live, real-time API integration with source OSS / NMS - ingestion is file-based CM dumps.

- Integration with ticketing systems (e.g. ServiceNow, Remedy) and external planning tools.

- Automated corrective actions, auto-remediation or closed-loop workflow orchestration.

- Writing any configuration back to the network - NETIQ is read-and-reconcile only.

- Real-time fault and performance management (FM / PM) - NETIQ audits configuration and inventory, not live alarms or counters.

**Search phrasing:** Questions using "disadvantages of NETIQ", "drawbacks of NETIQ", "weaknesses of NETIQ" or "cons of NETIQ" refer to the current-scope limitations listed above. Answer them as documented product-scope limitations, not as an unsupported subjective product review.

**Note:** Microwave, UBR, Transport, FTTH and Wireline are now in scope (Section 3.1); earlier drafts that listed these as future-phase items have been superseded by this version.

# 4 Assumptions, Dependencies & Constraints

## 4.1 Assumptions

- CM dumps are available from each in-scope domain on the agreed schedule.

- Source data carries the identifiers needed for normalisation and stitching.

- Users are provisioned with appropriate roles and circle / domain scope.

## 4.2 Dependencies

- Timely, complete exports from each source NMS / EMS.

- Network connectivity between collectors and source systems, and between users and the console.

- Infrastructure (compute, storage, database) sized per Section 22 and 24.

## 4.3 Constraints

- Data freshness is bounded by the source collection cadence.

- Stitching completeness depends on the quality and completeness of source data.

- Core, IP / Router and Fibre are roadmap domains and out of current scope (Section 33).

# 5 Stakeholders

The following organizational teams and entities have a direct stake in the NETIQ solution:

- Circle Operations Teams (RAN focus) — primary consumers of inventory and audit reports.

- Network Planning Teams (RAN dimension) — leverage NETIQ data for capacity planning.

- OSS/NOC Teams (RAN data alignment) — ensure consistency between NMS and operational systems.

- OEMs (Ericsson, Nokia, Huawei, Samsung) — responsible for CM dump delivery.

- Inventory & Data Governance Teams — ensure data accuracy and compliance policies are met.

# 6 Solution Context and Business Fitment

NETIQ is positioned as an audit and intelligence layer for RAN and MW within Airtel's OSS/BSS ecosystem. As networks scale in complexity and size, managing accuracy and consistency across inventory, configuration, and stitching layers becomes extremely difficult using traditional tools. Existing NMS systems are built for operations — not audits.

NETIQ is introduced as an AI-powered, discovery-driven, cross-domain NMS audit platform that operates independently of live OSS, using dumps, APIs, and flat files. It enables deep auditing, machine learning-based anomaly detection, predictive analytics, and actionable recommendations across RAN, MW, and other domains.

#### Business Benefits:

- Improve RAN inventory accuracy to ≥ 99.9%.

- Reduce Mean Time to Repair (MTTR) through improved network visibility.

- Detect and eliminate ghost/legacy elements from RAN.

- Enforce compliance with naming conventions and planned configurations.

• Reduce dependency on manual Excel-based audit processes.

- **High-Level Process Flow (RAN):** CM Dumps → Data Collection Layer → NETIQ → Audit & Validation → Dashboards / Reports / APIs **Dependencies:** • Timely delivery of CM dumps. • Updated Site ID mapping rules from the customer.

# 7 Solution Architecture

This section complements the High-Level Architecture (Section 8) and Module-Wise Design (Section 9) with the logical, deployment, integration and technology views of the solution.

_Figure 7-1: NETIQ High-Level Architecture - AI-powered audit & intelligence layer across the five platform layers._

## 7.1 Architecture Principles

- Single source of truth - one reconciled, audited model across all domains.

- Source-agnostic ingestion - vendor dialects normalised into a common model.

- Idempotent processing - re-ingesting a dump updates in place, never duplicates.

- Separation of concerns - distinct collection, intelligence, storage and presentation layers.

- Security by design - role-based access on every circle, domain and action.

## 7.2 Logical Architecture

Logically the platform is built from five cooperating layers:

|**Layer**|**Responsibility**|**Key outputs**|
|---|---|---|
|**Collection**|Scheduled collectors retrieve CM dumps from each domain’s NMS / EMS.|Raw dumps queued.|

|**Layer**|**Responsibility**|**Key outputs**|
|**Ingestion & Parsing**|Vendor-specific parsers normalise dumps into the common model.|Normalised records.|
|**Intelligence & Audit**|Validation, duplicate, mapping and compliance rules; AI inference.|Audited data + findings.|
|**Storage**|Persists normalised inventory,audit results and stitched paths.|Inventory& history.|
|**Presentation**|Web UI for dashboards, inventory, audit, analytics and topology under RBAC.|Role-aware console.|

## 7.3 Deployment / Infrastructure Architecture

NETIQ is a server-hosted, browser-accessed application. Processing, parsing, auditing, stitching and storage run server-side; users connect over the network to the web console (for example http://<server-ip>:8095). The deployment comprises an application / web tier, a processing tier (collectors, parsers, audit and stitching engines, scheduler) and a data store, which may be co-located or separated by environment and scale.

**To confirm:** Exact server topology, node counts, CPU / memory / storage and operating-system versions are deployment specific and should be confirmed with the infrastructure team and recorded in Section 24.

## 7.4 Integration Architecture

Integration is predominantly file-based and inbound: each domain’s NMS / EMS produces CM dumps that collectors retrieve on a schedule, after which the matching parser extracts fields into the common model. Outbound integration is via on-demand Excel / CSV export from any report. Section 11 specifies the interfaces in detail.

## 7.5 Technology Stack

|**Layer**|**Technology / Notes**|
|---|---|
|**Presentation**|Browser-based web application (modern browsers); no client install.|
|**Application / API**|Server-side application services exposing the console and reports.|
|**Processing**|Collector, parser, audit, stitching and scheduler components.|
|**Data store**|Persistent store for normalised inventory,audit results and stitched paths.|
|**Access / Security**|RBAC, authentication, session management, audit logging.|

**To confirm:** Specific products, versions and frameworks per layer are implementation choices to be recorded here for the delivered build.

## 7.6 Component Architecture

The platform is realised as a set of cooperating components. The table below lists each component, its responsibility and the key implementation considerations.

|**Component**|**Responsibility**|**Implementation notes**|
|**Collector**|Retrieve CM dumps from each domain source on schedule.|One collector profile per domain / source; supports archived (zip / tar) and flat files; records collection metadata.|
|**Parser registry**|Select and run the correct parser per vendor / technology.|Pluggable parsers keyed by file signature; new vendor formats added without changing the core.|
|**Normaliser**|Map vendor fields to the common data model.|Field-mapping definitions per parser; enforces data types, units and controlled vocabularies.|
|**Audit engine**|Execute validation / duplicate / mapping rules.|Rule-driven; each rule emits findings with severity and offending-element context.|
|**Stitching engine**|Resolve sites and build end-to-end paths.|Site matching followed by cross-domain link resolution and stitch scoring.|
|**Inference engine**|Infer Site / Node / Cell relationships with confidence.|Runs after stitching to close residual gaps; outputs an accuracy split.|
|**Data store**|Persist inventory, audit results and stitched paths.|Keyed on natural identifiers; carries source and insert / update time stamps for delta tracking.|
|**Web application**|Serve dashboards, reports, topology and administration.|Role-aware (RBAC); server-side filtering / pagination for large datasets.|
|**Scheduler**|Orchestrate the per-domain processing cycle.|Configurable cadence and order; guards against overlapping runs.|

_Figure 7-2: NETIQ Low-Level Architecture - component and data-flow view from source CM dumps to the web console._

## 7.7 Processing Pipeline & Scheduling

Each cycle is orchestrated by the scheduler as an ordered pipeline: collect, parse, normalise, validate, load, audit, stitch, infer and publish. Domains can run on independent cadences; within a domain the stages run in sequence so that auditing and stitching always operate on a fully loaded inventory. The scheduler prevents overlapping runs for the same domain and records start / end times and record counts per stage for monitoring (Section 27).

## 7.8 Logging, Error Handling & Reprocessing

- Every stage logs start / end, volumes processed and rejects, giving an audi table trail.

- Malformed or unparseable records are quarantined as rejects rather than failing the whole cycle, so a single bad file never blocks the run.

- Because loading is idempotent (upsert on natural keys), a failed or partial cycle can be safely re-run; reingesting the same dump updates records in place without duplication.

# 8 High-Level Architecture Overview

NETIQ operates independently of live OSS systems, using RAN and MW CM dumps as its primary inputs. The platform is structured around four key functional modules:

- Data Collection Layer: Ingests daily RAN and MW CM dumps from NMS systems.

- Intelligent Engine: An audit agent that validates RAN inventory, configurations, and stitching rules.

- • Recommendation Engine (Future Phase): Provides risk scoring and predictive analytics (out of current scope).

- Reporting Layer: Generates automated reports and dashboards for RAN and MW domains.

## 8.1 Data Import / Load Strategy

Each CM dump ingestion cycle is treated as a full load with the previous cycle's parsed data retained for delta computation. Key principles of the data import strategy are:

- Each CM dump ingestion is processed as a full load, adding the current cycle's parsed data alongside the previous cycle's records.

- Delta/difference computation is performed automatically against the previous day's dump size to support anomaly detection and trend monitoring.

- This approach ensures consistency across vendor dumps and prevents missed updates due to partial loads.

- Incremental difference-based updates may be considered in future phases to optimize processing time and storage, once parser stability and anomaly detection are validated.

## 8.2 Data Input & Sync Process

The following steps describe how NETIQ ingests, validates, and synchronizes network data for audit and reporting:

- **Step 1 — Daily CM Dump Ingestion:**

   - Circle-wise CM dumps (Ericsson & Nokia) are collected daily.

   - Dumps are copied from OSS folders to the NETIQ processing environment.

#### Step 2 — Parsing & Normalization:

- Vendor-specific parsers (Ericsson/Nokia) extract Node, Cell, Hardware, and attribute data.

- Data is normalized into a unified schema (ran_site, ran_node, ran_cell, ran_hw).

#### Step 3 — Database Load:

- Parsed and normalized records are loaded into the centralized NETIQ inventory database.

- Incremental loads are supported, with validation against the last baseline.

#### Step 4 — Validation & Consistency Checks:

- Dump Size Consistency Check: Compare file size and record count with the previous day. If the size reduces by more than 100 MB (RAN specific), the record is flagged as an anomaly.

- Attribute Completeness Check: Ensure mandatory fields (Site ID, Node ID, GPS, IP, Cabinet) are populated.

- Duplicate Check: Detect duplicate Node/Cell IDs, IPs, or VLANs.

Output: A validated, normalized, and site-mapped inventory dataset is made available daily. This dataset serves as the input for all Audit Rules, Reports, and Dashboards.

# 9 Module-Wise System Design

## 9.1 Data Collection Layer

The Data Collection Layer is responsible for the ingestion of RAN and MW CM dumps from Ericsson and Nokia NMS systems. Dumps are processed daily, and the output is stored in the ran_inventory database table for downstream audit processing.

- Inputs: RAN CM dumps (Ericsson, Nokia).

- Output Tables: ran_inventory.

- Processing Frequency: Daily.

## 9.2 Audit & Intelligence Engine

The Audit & Intelligence Engine applies a comprehensive set of validation rules to the ingested inventory data. It audits cell and node attributes such as PCI, TAC, EARFCN, detects duplicate configurations, and flags missing mandatory parameters.

- Functions: Audit rules for cell and node attributes (PCI, TAC, EARFCN, duplication, missing configs).

- Output Table: audit_results.

## 9.3 Stitching Engine

### 9.3.1 Basic Building Blocks of RAN Inventory Hierarchy

The RAN inventory is organized as a hierarchical structure from National level down to individual cell attributes: Nation → Circle → Site → Node → Cell → Attributes

- Site serves as the anchor of the hierarchy — all elements roll up to Site.

- Each Site contains one or more Nodes (eNodeB / gNodeB / SRAN).

- Each Node contains multiple Cells (4G LNCEL, 5G NRCELL, etc.).

- Each Cell has associated attributes (TAC, PCI, EARFCN, Bandwidth, GPS).

- Hardware components (Cabinets, Boards, RUs) are linked back to both Site and Node.

_Circle assignment is derived from the MCC/MNC value defined under the node or cell class. The MCC/MNC-toCircle mapping is maintained in the 'MCC MNC Mapping' tab of the 'Reporting and Attribute Details' Excel file._

### 9.3.2 Site Creation & Matching Logic

Site ID creation follows vendor-specific logic as defined in the dedicated 'Ericsson Attributes and Mapping' and 'Nokia Attributes and Mapping' reference documents. The key principles are:

- Site ID can be derived from either Node or Cell level data, with Cell having priority over Node.

- • Where naming is inconsistent, NETIQ applies parsing rules combined with static sheet overrides as defined in the nomenclature sections of the Ericsson and Nokia mapping documents.

- GPS coordinates, Cell IDs, and TACs are used to cross-validate and map entries to the correct Site.

Site ID Source Priority Rules:

- If Site IDs derived from both Cell name and Node name match, Site ID Source = 'Same in Cell and Node'.

- If Site IDs differ between Cell and Node derivations, Site ID Source = 'Cell Name'.

- If Site ID is derived from a static sheet or customer-approved entry, Site ID Source = 'Manual/Customer Approved'.

## 9.4 Reporting & User Interface

The Reporting and UI module delivers structured audit outputs across the following report types:

- RAN Node Report: Captures node inventory, GPS coordinates, cabinet details, IP/VLAN, and MME/SGW information.

- RAN Cell Report: Covers cell configuration including TAC/PCI/Admin Status/ARFCN/Bandwidth and CGI.

- RAN Hardware Report: Documents boards, serial numbers, product codes, and hardware versions.

- Dashboards: Provide real-time visibility into audit status, top violations, circle scorecards, ticket closure tracking, and SLA heatmaps.

- Report Formats: Excel and CSV, including circle-level breakdowns and trend analysis.

## 9.5 Database Design Summary

The NETIQ database schema is organized around three primary data domains:

- ran_inventory: Stores all parsed RAN CM data.

- audit_results: Captures outcomes from all audit rule evaluations.

- stitched_paths: Maintains the Node-Site-Cell mapping results.

## 9.6 Data Collection — Implementation Detail

The collection and ingestion path is implemented as a deterministic sequence so that the same dump always yields the same normalised result.

1. Detect new files for the cycle and de-archive any compressed bundles.

2. Identify vendor and technology from the file signature / naming and select the parser.

3. Extract fields into the common model using the parser’s field-mapping definition.

4. Validate mandatory fields, data types, ranges and controlled values; route failures to rejects.

5. Upsert clean records on natural keys, stamping source and insert / update time stamps.

**Note:** Reject handling is explicit: rejected rows are retained with a reason code so data owners can correct the source and have the records re-ingested next cycle.

## 9.7 Audit & Intelligence Engine — Implementation Detail

Audits are rule-driven. Each rule belongs to a family (Validation, Duplicate or Mapping), targets an element type, encodes a check, and assigns a severity to any finding.

|**Rule attribute**|**Purpose**|
|---|---|
|**Family**|Validation / Duplicate / Mapping classification.|
|**Scope**|Element type and domain the rule applies to.|
|**Logic**|The condition evaluated against each element.|
|**Severity**|High / Medium / Low weightingof a finding.|
|**Finding context**|Offending element, circle and values needed to act.|

Findings are persisted per cycle and aggregated into the dashboard Audit Insights and the per-report views, so the same finding is visible both as an analytic and as an actionable row. A finding clears automatically once the corrected data is re-ingested.

## 9.8 Stitching Engine — Algorithm Detail

Stitching converts isolated inventories into connected paths in two phases - site resolution then path construction.

6. Resolve every element to a physical site using site identifiers, co-location and, where needed, geoproximity; reconcile sites reported differently by different domains.

7. Construct end-to-end paths by linking resolved sites and elements across domains (RAN - MW - UBR - FTTH - Wireline - Aggregation - IP - Core).

8. Classify each site / path as Fully stitched, Partial, Unresolved or Error and compute the overall stitch percentage.

**Detailed logic:** The rule-level E2E RAN service stitching logic — parent transmission discovery, VLAN-group probability matching, L2 / AGW classification, Core association, TXN Link ID, circuit labels, the AI Audit Engine and confidence scoring — is specified in **§9.10** . Its output report is defined in **§15.9** and its dashboard KPIs in **§18.4** .

_Figure: NetIQ Topology — stitched network with stitch-quality summary (live tool)._

## 9.9 AI Inference — Implementation Detail

Where the raw data does not state a relationship, the inference engine proposes the most probable Site / Node / Cell association from surrounding evidence and reports a confidence / accuracy split, so directly discovered facts are never silently mixed with inferred ones. Accepted inferences feed back into stitching, improving the stitch percentage cycle over cycle.

_Figure: RAN AI Site Inference — inferred associations with accuracy split (live tool)._

## 9.10 AI-Driven RAN Service Stitching — End-to-End Logic

This section consolidates the complete AI-driven architecture and rule set for End-to-End (E2E) RAN Service Stitching, as defined in the source design document **AI-Driven RAN Service Stitching Solution (updated 29Sep-2026)** . Starting from the **RAN IP Report** as the primary data source, each RAN service is traced through its parent transmission chain (MW, UBR or FTTH) to the first Wireline node — the **L2 (Access POP)** — then to the **Aggregation Gateway (AGW, L3 POP)** , and finally to the **Core** node. All logic operates exclusively on deployed NMS inventory and live logical configuration data.

The solution introduces **VLAN-group probability matching** as the primary technique for identifying the correct MW port when several candidates exist, and applies a fallback chain (UBR → FTTH → 100 m proximity) for RAN sites with no directly collocated transmission equipment. An **AI Audit Engine** continuously monitors for missing connections, evaluates free inventory against planning data, and auto-suggests candidate links with confidence scores.

**The five steps of the stitching logic in brief (a summary of 9.10.5 to 9.10.9):**

- **Step 1 — RAN service and plane (9.10.5):** every IP record of the RAN IP Report becomes one service with the key RAN Node ID : Technology : Plane : IP. S1-U (4G) and N3 (5G) are UPLANE, S1-MME and N2 are CPLANE, OAM and O1 are MPLANE.
- **Step 2 — Parent transmission node (9.10.6):** find the one MW, UBR, FTTH or Wireline node the RAN node connects to. For MW, the port with the highest VLAN-group match % wins. Without MW the fallback is UBR, then FTTH, then an MW node with a free port within 100 m.
- **Step 3 — Hop chain to the Wireline site (9.10.7):** follow the MW, UBR or FTTH Link Report hop by hop until a site with a Wireline node is reached. MW checks the service VLAN at every hop; UBR and FTTH do not.
- **Step 4 — L2 (Access POP) to AGW (L3) (9.10.8):** if the Gateway IP is on the first Wireline node (WAN IP), that node is the AGW (L3). If only the VLAN is there, it is the L2 (Access POP), and the AGW is found through the Wireline Link Report or joined by a default cloud connection.
- **Step 5 — Core node (9.10.9):** the Core IP Report gives the Core node of the RAN node. The AGW is joined to it by a physical link, or by an IP Cloud connection when there is none. UPLANE ends at the SGW (4G) or UPF (5G), CPLANE at the MME (4G) or AMF (5G).

A service that doesn't meet a step's condition goes to the AI Audit Engine (9.10.15). The confidence score (9.10.17) then gives its status.

### 9.10.1 Challenges Addressed

|**Component**|**Challenge Solved**|**Solution**|
|---|---|---|
|**TX Node Identification**|Multiple MW ports may carry the same VLAN|VLAN-group probability match: the port with the highest match % wins|
|**POP Classification**|Role of the first Wireline node (L2 or L3)is ambiguous|Gateway IP present on the first Wireline node → AGW(L3);absent → L2(Access POP)|
|**No-TX Sites**|RAN sites with no collocated MW / UBR / FTTH|100 m proximity search for an MW node with a free ETH / GETH / FETH / SFP port|

---|---|
|**Component**|**Challenge Solved**|**Solution**|
|**Core Connection**|Core may have no physical TX link from the AGW|Wireline TX link traversal; fallback to an IP Cloud connection|
|**Audit & Gap Detection**|Missing links are silent in standard reports|AI Audit Engine flags each gap with evidence type and an auto-suggestion|

### 9.10.2 Stitching Logic Change History

The stitching rule set has evolved through the following reviewed changes in the source design document. They are listed here for trace ability; every change is reflected in the sub-sections that follow.

|**S.No**|**Date**|**Changed By**|**Description of Change**|**Remarks**|
|---|---|---|---|---|
|**1**|08-04-2026|Prachi Soor|Report names changed: Transmission Node Report (MW Node Report) and (UBR Node Report) → Transmission Node Report with Node Category "MW" / "UBR"|Reviewed by Mohan Saini|
|**2**|14-04-2026|Prachi Soor|TX Link ID logic|Reviewed by Mohan Saini|
|**3**|23-04-2026|Ankit Bhardwaj|Confidence Score Methodology|Done by Ankit Bhardwaj|
|**4**|28-04-2026|Ankit Bhardwaj|L2 to AGW L3 discovery & TX Link ID logic|Done by Ankit Bhardwaj|
|**5**|04-05-2026|Mohan Saini|AGW (L3) discovery (Result B only)|Done by Mohan Saini|
|**6**|05-05-2026|Prachi Soor|Confidence Score Methodology (revision)|Reviewed by Nitesh Kumar|
|**7**|06-05-2026|Prachi Soor|Stitching output — latitude and longitude columns added|Reviewed by Mohan Saini|
|**8**|06-05-2026|Prachi Soor|Site location (latitude and longitude) logic|Reviewed by Mohan Saini|
|**9**|06-05-2026|Prachi Soor|Input data sources|Reviewed by Mohan Saini|
|**10**|07-05-2026|Nitesh Kumar|Addition of AI audit for service stitching|—|
|**11**|07-06-2026|Nitesh Kumar|Enhanced WAN IP matching to support comma-separated WAN IP values in Wireline_IP_VLAN_Report|—|
|**12**|30-06-2026|Prachi Soor|Step 4 — L2 to AGW L3, Case D (same-service / alternate IP AGW validation)|Reviewed by Nitesh Kumar|
|**13**|19-09-2026|Mohan Saini|L2 and L3 circuit label addition|—|
||||Port Type removed from stitching report; FETH interface||
|**14**|28-09-2026|Mohan Saini|added for internal link connections; free-port selection logic for internal link connectivity (AI-inferred case)|—|

### 9.10.3 High-Level Solution Architecture

The stitching engine is a six-layer processing pipeline — multi-source NMS ingestion, service-entity construction, transmission path discovery, Wireline POP classification, Core association and output / confidence scoring — followed by the AI Audit Engine, which runs after each publish and feeds corrections back into the pipeline (L-6 → L-1 audit feedback loop).

---|---|
|**Layer**|**Function**|**Key Rules / Techniques**|
|**L-2 Service Entity &** **Plane**|Build a unique service key per RAN IP and classify the plane|Key = RAN_Node_ID : Technology : Plane : IP; S1- U/N3 → UP,S1-MME/N2 → CP,OAM/O1 → MP|
|**L-3 Transmission Path** **Discovery**|Identify the parent MW / UBR / FTTH node and trace the hop chain|VLAN-group probability match; graph traversal; UBR / FTTH fallback; 100 m proximity search|
|**L-4 Wireline POP** **Classification**|Classify the first Wireline node as L2 (Access POP)or AGW(L3)|Gateway IP lookup against WAN IP; VLAN trace; default cloud connection|
|**L-5 Core Node** **Association**|Connect the AGW to the Core node|Wireline TX link traversal; IP Cloud inference via Core IP Report|
|**L-6 Output &** **Confidence**|Publish the E2E stitching report per service,score it and flag gaps|Confidence 0–100; TX_SUGGESTION_FLAG; audit flags|

### 9.10.4 Input Data Sources

The solution consumes thirteen NMS report types. All inputs are deployed inventory or live configuration data — no performance KPIs or alarm data are consumed. The Planned vs Configured Link Report is used only by the AI Audit Engine as supporting evidence.

|**#**|**Input Report**|**Domain**|**Key Fields Used**|
|---|---|---|---|
|**1**|RAN IP Report|RAN|NODE ID, IP ADDRESS, VLAN, GATEWAY IP, SUBNET, NODE TYPE, LATITUDE, LONGITUDE|
|**2**|Transmission Node Report|MW / UBR|NODE ID,NODE TYPE,SITE ID,EMS/NMS IP,NODE CATEGORY|
|**3**|Port Report|MW|NODE ID, PORT NAME, PORT TYPE (ETH / GETH / FETH / SFP), VLAN TRUNK, PORT STATUS|
|**4**|MW Link Report|MW|LINK ID, SITE 1, SITE 2, NE ID 1, NE ID 2, FREQ CHANNEL TX, FREQ CHANNEL RX, NE1/NE2 CABINET INDEX, NE1/NE2 SHELF INDEX, NE1/NE2 SLOT, NE1/NE2 INDEX ON SLOT, NE1/NE2 PORT,D-XPIC TX / RX FREQUENCY|
|**5**|UBR Link Report|UBR|TRANSMISSION LINK ID, SITE 1, SITE 2, NODE 1 / NODE 2 ID, CABINET INDEX, SHELF INDEX, SLOT INDEX, INDEX ON SLOT, PORT INDEX|
|**6**|FTTH Node Report|FTTH / GPON|NE ID,NE NAME,OLT Name,SITE ID,M6 Location|
|**7**|FTTH Link Report|FTTH / GPON|Node A ID, Node A Interface, Node B ID, Node B Interface, Accuracy Level|
|**8**|Wireline Node Report|Wireline|NE ID (IP), NE NAME, Site ID, Model, Node Type, Manufacturer, M6 Location,Node Domain,Tier|
|**9**|Wireline Link Report|Wireline|Link Name, Node A ID, Node B ID, Link Label (Link Type)|
||||NODE ID, NODE NAME, SITE ID, Node Interface, Physical Interface,|
|**10**|Wireline IP_VLAN Report|Wireline|Port Label, VLAN ID, SVLAN, WAN IP, L2 Circuit (ID), L3 Circuit ID, L2VPNID_Name|
|**11**|Core Network (Core IP Report)|Core|DESTINATION NODE IP, DESTINATION NODE NAME, SITE ID, NODE TYPE, EMS IP, IP NAME|
|**12**|Site Report (+ Default LATITUDE_LONGITUDE sheet)|RAN / MW / UBR etc.|SITE ID, LATITUDE, LONGITUDE|
|**13**|Planned vs Configured Link Report|MW / UBR|Planned HOP Site A, Planned HOP Site B, Planned HOP NMS STATUS (AI audit only)|

### 9.10.5 Step 1 — RAN Service Entity & Plane Classification

The RAN IP Report is the primary source. Every IP address record is classified into a unique service entity using the composite key and the plane-classification rules below.

|**Key Component**|**Source Field**|**4G Rule**|**5G Rule**|
|---|---|---|---|
|**RAN Node ID**|NODEID|Same|Same|
|**Technology**|Derived from NODETYPE|eNodeB / SRANBS → 4G|gNodeB → 5G|
|**Plane Type**|DESCRIPTION / INTERFACE|UPLANE → S1-U, CPLANE → S1-MME, MPLANE → OAM|N3 → UPLANE, N2 → CPLANE, O1 → MPLANE|
|**Source IP**|IPADDRESS|IPv4 / IPv6 service IP|IPv4 / IPv6 service IP|
|**Gateway IP**|GATEWAY|Plane-specific GATEWAY IP|Plane-specific GATEWAY IP|
|**VLAN**|VLAN|Service VLAN — primary match key|Service VLAN — primary match key|

**Composite Service Key:  RAN_Node_ID : Technology : Plane Type : IP_Address** — e.g. MRBTS90550:4G:UP:100.120.0.90. This key uniquely identifies every row in the E2E stitching report.

**Note:** If any stitching condition in this step is not met, the service is handed to the AI Audit Engine and resolved using the rules in **9.10.15 (AI Audit for Service Stitching)** .

### 9.10.6 Step 2 — Parent Transmission Node Discovery

The core innovation of the solution is VLAN-group probability matching. Rather than requiring an exact VLAN match on a single port, the engine computes a match percentage across the full VLAN group of the RAN service and selects the MW port with the highest match score.

_Figure: Parent transmission discovery — evaluation order and downstream tracing._

#### 9.10.6.1 Mandatory Parent Transmission Uniqueness Rule

- A RAN node shall have **only one active parent transmission connection** for the stitching of all its services.

- The parent transmission device is identified using the applicable VLAN / service matching rules. Once a valid parent MW / UBR / FTTH / Wireline device is established for the RAN node, the engine **reuses the same RAN-to-transmission connection for all applicable services** of that node and shall not create separate RAN physical connections towards different (or the same) transmission devices merely because another service / IP record produces an alternate candidate.

- For MW, selection follows the VLAN-group probability rule: the highest VLAN Match % wins; ties follow the port-index rule. Other candidate devices shall not be stitched as additional RAN parent connections.

• Where service-specific VLAN evidence conflicts with the already-identified parent device, the affected service is sent to AI Audit as an exception rather than creating a second RAN-to-transmission connection. **Example:** RAN device MRBTS-902310 has three 4G VLANs (UP / CP / MP) while its parent MW node carries only one of them. The same VLAN-matched connection port is used for all three services, and AI uses it to identify the AGW / Access node.

#### 9.10.6.2 Wireline vs MW Connection Hierarchy

The hierarchy below decides which RAN connection is created. UBR or FTTH may be used in place of MW where no MW node is present.

|**Scenario**|**Wireline VLAN** **Check**|**MW VLAN** **Check**|**AI Stitching Decision**|**Connection to** **Create**|
|---|---|---|---|---|
|**1. All RAN VLANs available** **on Wireline**|ALL VLANs MATCH|Not required|Prefer Wireline and bypass MW|RAN → Wireline|
|**2. All VLANs on both** **Wireline and MW**|ALL VLANs MATCH|ALL VLANs MATCH|Wireline preferred — direct path available|RAN → Wireline|
|**3. Some VLANs missing on** **Wireline, all on MW**|PARTIAL / missing|ALL VLANs MATCH|Select MW as RAN parent TX|RAN → MW → Wireline|
|**4. No RAN VLAN on** **Wireline, all on MW**|NO MATCH|ALL VLANs MATCH|Select MW as parent|RAN → MW → (MW hop chain) → Wireline|
|**5. All VLANs on Wireline,** **partial on MW**|ALL VLANs MATCH|PARTIAL|Prefer Wireline|RAN → Wireline|
|**6. Partial VLANs on both;** **neither complete**|PARTIAL|PARTIAL|Check AGW configuration match and follow the AI suggestion|AI Audit / candidate path|
|**7. No VLAN on Wireline,** **partial on MW**|NO MATCH|PARTIAL|MW is a candidate only; follow the path for the matched VLAN and check the AGW for all|AI-suggested RAN → MW|
||||Do not create a confirmed||
|**8. No VLAN on either MW** **or Wireline**|NO MATCH|NO MATCH|RAN → MW or RAN → Wireline link on co-location alone|AI Audit / planning / fallback logic|

#### 9.10.6.3 Wireline / MW Connectivity Identification (Direct Cable)

#### Condition 1 — RAN directly connected to Wireline

Match the **SITE ID** of the RAN IP Report with the **SITE ID** of the Wireline Node Report. If a match is found, the connection is identified as a Wireline link and classified as follows:

- **RAN directly connected to AGW (L3):** the **VLAN** of the RAN IP Report matches the **VLAN ID** of the Wireline IP_VLAN Report **and** the RAN **Gateway IP** matches the **WAN IP** of the Wireline IP_VLAN Report → connection RAN → AGW (L3).

- **L2 identification (VLAN match only):** the VLAN matches the VLAN ID of the Wireline IP_VLAN Report but the Gateway IP is absent or matches no WAN IP value → connection RAN → L2 (Access POP).

- **MW node identification:** if Condition 1 is not fulfilled, follow MW Node Identification (9.10.6.4); identify the MW node and then trace connectivity to the L2.

**Note:** The RAN Gateway IP is held in the **WAN IP** column of the **Wireline_IP_VLAN_Report** . Where several WAN IPs are present they are comma-separated: the matching logic splits the WAN IP field on the comma delimiter and compares the RAN Gateway IP against each individual address.

**Note:** If any stitching condition in this step is not met, the service is handed to the AI Audit Engine and resolved using the rules in **9.10.15 (AI Audit for Service Stitching)** .

#### 9.10.6.4 MW Node Identification — VLAN Probability Match

   - Extract the full VLAN group for the RAN Site ID: all **VLAN** values of the RAN IP Report for the same RAN Site ID and technology.

   - For every MW node collocated at the RAN site (same Site ID in the Transmission Node Report with Node Category = "MW"):

      - Scan all ETH, GETH, FETH and SFP ports of that MW node in the Port Report.

      - For each port compute **Match % = (VLANs in common with the RAN VLAN group) ÷ (total VLANs in the RAN VLAN group) × 100** .

      - If several ports on the same MW node exceed the threshold, select the port with the highest Match %; ties are broken by port index (lowest wins).

      - If several MW nodes at the same site qualify, select the node with the overall highest Match % across its best port.

   - If no MW node is found at the RAN site, proceed to UBR Node Identification (9.10.6.5).

**VLAN priority match (RAN IP Report "VLAN" vs Port Report "VLAN TRUNK", same site as the RAN node)**

|**Priority**|**Match Level**|**Rule**|
|---|---|---|
|**Priority 1**|100%|The RAN node VLAN set matches 100% with the VLAN TRUNK of the port|
|**Priority 2**|≥ 80%|The RAN node VLAN set matches at least 80% with the VLAN TRUNK of theport|
|**Priority 3**|≥ 70%|The RAN node VLAN set matches 70% or more with the VLAN TRUNK of the port|

**Threshold:** Default match threshold is **70%** , operator-configurable per circle. Matches below the threshold are recorded with the **VLAN_MISMATCH** audit flag and escalated to the AI Audit Engine.

**Note:** If any stitching condition in this step is not met, the service is handed to the AI Audit Engine and resolved using the rules in **9.10.15 (AI Audit for Service Stitching)** .

#### 9.10.6.5 UBR Node Identification

   - If no MW node is found at the RAN site, check the Transmission Node Report with Node Category = "UBR" for a UBR node at the same site.

   - If a UBR node is identified, create the RAN ↔ UBR connection using the default interface mapping: **RAN node Slot 0 / Port 1 (0/1)** and **UBR node Slot 0 / Port 2 (0/2)** .

   - Identify the far-end UBR node using the UBR Link Report, then determine whether the far-end site holds an MW node or a Wireline node by matching the site details.

   - Continue tracing towards the MW / Wireline node based on the matched far-end site: (a) a site with MW nodes — apply the MW VLAN match rule at that site; or (b) a Wireline node site — proceed to Step 4.

   - If no UBR node is found at the RAN site, proceed to the FTTH fallback (9.10.6.6).

#### 9.10.6.6 FTTH Fallback

   - If neither MW nor UBR is identified at the RAN site, check the FTTH Node Report for an **FTTH ONT** at the same site.

   - If found, create an internal connection between the RAN node (Site A) and the FTTH node at that site.

   - • Trace the route FTTH → FTTH (FTTH Site A → FTTH Site B) using the FTTH Link Report accuracy chain **L1 → L2 → L3 → L4** . FTTH Site B connects directly to a Wireline node site.

#### 9.10.6.7 Proximity Search — No Collocated TX Equipment

   - If no MW, UBR or FTTH node exists at the RAN site, compute the Haver sine distance (9.10.16) from the RAN site coordinates to all other sites in the Transmission Node Report with Node Category = "MW".

   - Filter to sites within **100 metres** of the RAN site.

   - At each candidate site, check the Port Report for any ETH / GETH / FETH / SFP port that is free (not present in the MW Link Report as SITE 1 or SITE 2) and whose VLAN TRUNK contains at least one RAN service VLAN.

- If a qualifying free port is found, create a **SUGGESTED** internal link between the RAN node and that MW node: TX_SUGGESTION_FLAG = Y; SUGGESTION_METHOD = PROXIMITY_100M; record the distance.

- If no site within 100 m qualifies, raise the **NO_TX_NODE** audit flag and proceed with L2 identification using Gateway IP matching only (no TX chain).

**Note:** The RAN Gateway IP is held in the **WAN IP** column of the **Wireline_IP_VLAN_Report** . Where several WAN IPs are present they are comma-separated: the matching logic splits the WAN IP field on the comma delimiter and compares the RAN Gateway IP against each individual address.

### 9.10.7 Step 3 — Hop Chain to the Wireline Site

#### 9.10.7.1 MW Hop Chain to Wireline Site

Once the parent MW node is identified, the engine traces the MW hop chain from the RAN-side MW node towards the first Wireline node site. At each hop the VLAN presence is verified to confirm that the RAN service VLAN is carried forward.

- Follow the MW Link Report: from the RAN-side IDU (SITE 2), identify the next IDU via the link end-point.

- • At each intermediate MW node, verify that the RAN VLAN is present on the incoming (SITE 1) port using the same VLAN probability match.

- If the VLAN disappears at any hop, flag **MISSING_TX_HOP** to the AI Audit Engine and continue traversal from the last confirmed hop.

- Continue until an MW node located at a Wireline node site is reached (i.e. the Site ID appears in the Wireline Node Report), then create an internal link between the final MW / UBR node and the Wireline node at that site.

- If an MW node site is identified at the Wireline site from the MW Link Report, create the connection from that MW site using the slot / port details defined in the link.

- Select the Wireline-end port based on VLAN availability in the Wireline IP_VLAN Report (VLAN ID column) for the corresponding Wireline node / site.

- If the RAN VLAN ID is not matched on the Wireline node at the parent MW site, check an alternate MW hop chain leading to another Wireline node that carries the same RAN VLAN.

**Note:** If any stitching condition in this step is not met, the service is handed to the AI Audit Engine and resolved using the rules in **9.10.15 (AI Audit for Service Stitching)** .

**Note:** The RAN Gateway IP is held in the **WAN IP** column of the **Wireline_IP_VLAN_Report** . Where several WAN IPs are present they are comma-separated: the matching logic splits the WAN IP field on the comma delimiter and compares the RAN Gateway IP against each individual address.

#### 9.10.7.2 UBR Hop Chain to Wireline Site

Once the parent UBR node is identified (9.10.6.5), the engine traces the UBR hop chain from the RAN-side node towards the first Wireline node site. **No VLAN verification is required at each hop** ; Site A / Site B (the far end of the RAN-matched site) is used to determine the path until the Wireline node is reached.

- Follow the UBR Link Report: from the RAN-side UBR (SITE 2), identify the next UBR via the link endpoint.

- If the far end contains an MW node and is not a Wireline site, create an internal link with the MW node per the UBR-to-MW internal-link rule.

- Continue until an MW or UBR node at a Wireline node site is reached (Site ID present in the Wireline Node Report).

- Create an internal link between the final MW / UBR node and the Wireline node at that site per the applicable rule (MW-to-Wireline or UBR-to-Wireline).

- For an MW-to-Wireline internal link, select the MW port with the VLAN matching rule (VLANs from the RAN IP Report for the respective node), following the interface priority **SFP → FETH → GETH → ETH** .

- If a UBR node site is identified at the Wireline site from the UBR Link Report, create the connection from that UBR site using the slot / port details of the link.

- Select the Wireline-end port based on VLAN availability in the Wireline IP_VLAN Report (VLAN ID column) for the corresponding Wireline node / site.

**Note:** If any stitching condition in this step is not met, the service is handed to the AI Audit Engine and resolved using the rules in **9.10.15 (AI Audit for Service Stitching)** .

**Note:** The RAN Gateway IP is held in the **WAN IP** column of the **Wireline_IP_VLAN_Report** . Where several WAN IPs are present they are comma-separated: the matching logic splits the WAN IP field on the comma delimiter and compares the RAN Gateway IP against each individual address.

#### 9.10.7.3 FTTH Hop Chain to Wireline Site

Once the parent FTTH node is identified (9.10.6.6), create an internal link between the RAN node (Site A) and the FTTH node (Site B) using the default interface mapping **RAN side Slot 0 / Port 1 (0/1)** and **FTTH side Slot 1 / Port 1 (1/1)** . The engine then traces the FTTH hop chain towards the MW / Wireline path until the first Wireline node site is reached:

- No VLAN validation is performed; the route is identified only by Site A / Site B matching in the FTTH Link Report with the RAN-connected node.

- Follow the FTTH Link Report: from the RAN-side ONT (SITE A), identify the next node (OLT / SITE B) via the link end-point.

- If the far end contains an MW node and is not a Wireline site, create an internal link with the MW node using the VLAN matching rule.

- Continue until an MW or FTTH node at a Wireline node site is reached, then create an internal link between the final MW / FTTH node and the Wireline node at that site.

**Note:** The RAN Gateway IP is held in the **WAN IP** column of the **Wireline_IP_VLAN_Report** . Where several WAN IPs are present they are comma-separated: the matching logic splits the WAN IP field on the comma delimiter and compares the RAN Gateway IP against each individual address.

### 9.10.8 Step 4 — L2 (Access POP) to AGW (L3)

#### 9.10.8.1 Gateway IP Classification Rule

The first Wireline node reached from the hop chain must be classified as either **L2 (Access POP)** or **AGW (L3)** . The **GATEWAY IP** is the plane-specific value from the RAN IP Report for the service record; the engine searches the Wireline IP_VLAN Report of the first Wireline node for an interface whose **WAN IP** matches it.

|**Case**|**Condition on the first Wireline node**|**Result**|
|---|---|---|
|**Case A**|Gateway IP found under WAN IP (with VLAN ID, or Gateway IP only)|Classify the node directly as**AGW (L3)**; no separate L2 exists in this path. Record it as the AGW site and proceed to Core Node Association.|
|**Case B**|Gateway IP not found under WAN IP, but the RAN VLAN ispresent under VLAN ID|Classify the node as**L2 (Access POP)**, then establish the connection via AGW(L3)Discovery (9.10.8.2).|
|**Case C**|Neither Gateway IP nor VLAN found|Identify another Wireline node site via the MW hop chain of another service path (9.10.7.1) and re-evaluate using Case A or B. If still unresolved, raise an AI audit case to determine the correct L2 / AGW classification.|
|**Case D**|Gateway IP not found for this IP, but another IP of the same RAN Node + Technology+ Plane is stitched to an AGW|Apply the Same-Service / Alternate IP & IP-Version AGW Validation (9.10.8.3).|

**Note:** The RAN Gateway IP is held in the **WAN IP** column of the **Wireline_IP_VLAN_Report** . Where several WAN IPs are present they are comma-separated: the matching logic splits the WAN IP field on the comma delimiter and compares the RAN Gateway IP against each individual address.

#### 9.10.8.2 AGW (L3) Discovery (Case B only)

   1. When L2 is identified by the Gateway IP Classification Rule, match the RAN IP Report **VLAN** against the **VLAN ID** column of the Wireline IP_VLAN Report to identify the actual connected Wireline node.

   2. From the identified L2 node, traverse the **Wireline Link Report** to find the next Wireline node that is present in the Wireline IP_VLAN Report with the RAN **GATEWAY IP** under the WAN IP column for the same service.

   3. If found, that node is the **AGW (L3)** ; record it as AGW_SITE_ID and create the physical connection record **L2 → AGW (L3)** via the TX link in the Wireline Link Report.

   4. If not found via TX-link traversal, search the Wireline IP_VLAN Report across all nodes for a row where the RAN Gateway IP matches WAN IP and the RAN VLAN matches VLAN ID — or where only the Gateway IP matches. If found, take that node site as AGW_SITE_ID and create a **default cloud connection** from L2 to AGW (L3).

5. If the Gateway IP is not found under WAN IP anywhere, assign **"Default_AGW"** as the Site ID and Node ID for the AGW details (A-End / Z-End or Site ID L3), raise the **MISSING_AGW** audit flag and mark the AGW as unresolved pending audit.

#### 9.10.8.3 Same-Service / Alternate IP & IP-Version AGW Validation

Before assigning Default_AGW to any RAN IP service, the engine checks whether another IP service of the same **RAN Node ID + Technology + Plane / Service Type** has already been stitched to an actual AGW.

- **Example:** a RAN node has several 4G S1-U / UPLANE IP records (IPv4 / IPv6 or multiple addresses). One record has a valid Gateway / WAN-IP configuration on an identified AGW; another has none. The discovered AGW is treated as **reference evidence only** and is **not** inherited automatically by the unmatched IP service.

|• The unmatch configuration complete the|ed IP is validated on its own VLAN and Gateway IP / WAN IP against the Wireline . If no corresponding live AGW configuration exists, Default_AGW is**not**created merely to  path.|
|---|---|
|**Output Field**|**Value**|
|**Stitching Status**|UNRESOLVED|
|**Audit Flag**|MISSING_AGW / SUSPECT_NON_LIVE_SERVICE|
|**Remark**|Same Technology / Plane service is active on the identified AGW through another IP / IP version|
|**Reference AGW**|The AGW of the alternate IP / IP version may be displayed as a Reference AGW, but no confirmed logical connection is created without configuration evidence|

This is consistent with the principle that AGW identification is based on service-specific Gateway IP and Wireline WAN-IP evidence, and that a missing Gateway IP leads to MISSING_AGW / unresolved handling.

#### 9.10.8.4 Mandatory Rule — L2 to AGW (L3 POP) Connectivity

Once an L2 is identified, the system must establish a connection to the corresponding AGW (L3 POP): a **physical connection** when available in the Wireline Link Report, otherwise a **default cloud (logical) connection** .

**Default Cloud Connection:** When no Wireline TX link exists between L2 and AGW, the path is represented as an IP Cloud segment drawn with a dashed line in all views; the confidence score for this segment is reduced by 30 points.

**Note:** The RAN Gateway IP is held in the **WAN IP** column of the **Wireline_IP_VLAN_Report** . Where several WAN IPs are present they are comma-separated: the matching logic splits the WAN IP field on the comma delimiter and compares the RAN Gateway IP against each individual address.

### 9.10.9 Step 5 — Core Node Association

1. After confirming the AGW (L3 POP), identify the Core node by matching the **NODE ID** of the Core Network (Core IP Report) with the **NODE ID** of the RAN IP Report and retrieve the corresponding **DESTINATION NODE IP** .

2. Where a NODE ID has several IP ADDRESS entries in the RAN IP Report, any one IP ADDRESS of that NODE ID may be selected.

3. Using the same NODE ID, retrieve the **IP NAME** from the Core IP Report according to the PLANE TYPE mapping: **UPLANE → S1-U** , **CPLANE → S1-MME** . **MPLANE is ignored** for Core mapping. Where several IP NAME records exist for one PLANE TYPE, any one record may be selected.

4. Search the AGW site in the Wireline Link Report for any link to a site present in the Core IP Report. If found, create a **physical** AGW → Core connection (solid line in all views).

5. If no Wireline TX link is found, create an **IP CLOUD** connection from the AGW to the Core node, matched in the Core IP Report using the DESTINATION NODE IP.

6. Assign the Core node type by plane: **UPLANE → SGW (4G) / UPF (5G)** ; **CPLANE → MME (4G) / AMF (5G)** ; MPLANE → OAM gateway.

7. If the DESTINATION NODE IP is not found in the Core IP Report, raise the **MISSING_CORE** audit flag.

### 9.10.10 Internal Link Creation Rules

Internal links represent logical connections between collocated nodes at the same physical site. They are created before any inter-site link is resolved.

|**Condition**|**Internal Link Created**|**Priority**|
|---|---|---|
|**RAN node + MW node at the** **same Site ID**|RAN ↔ MW IDU (VLAN from VLAN TRUNK matched on ETH / GETH / FETH / SFP)|Priority 1 — intra-site, same domain|
|**RAN node + UBR node at the** **same Site ID**|RAN ↔ UBR (same site only; no VLAN check)|Priority 1 — intra-site, same domain|
|**MW node + Wireline node at the** **same site**|MW IDU ↔ Wireline node (VLAN match)|Priority 2 — intra-site, cross domain|
|**FTTH ONT + Wireline node at the** **same site**|FTTH ONT ↔ Wireline (via FTTH link)|Priority 2 — intra-site, cross domain|
|**RAN-only site, MW within 100 m**|RAN ↔ MW (SUGGESTED — proximity)|Priority 3 — proximity fallback|
|**UBR connects to MW at a** **different site**|UBR ↔ MW (via UBR Link Report)|Priority 2 — inter-site TX link|

### 9.10.11 TXN Link ID Logic

The TXN Link ID names each connection in the output report. Port Type is no longer a separate report column (change 14); the port type remains embedded in the TXN Link ID and interface values.

#### 9.10.11.1 Internal Links (A-End and Z-End on the same site)

General format: **<SITE A NODE NAME> <PORT TYPE> <SLOT INDEX>/<PORT INDEX> _ <SITE B NODE NAME> <PORT TYPE> <SLOT INDEX>/<PORT INDEX>** — for links ending on a Wireline node the Z-End part is **<SITE B NODE NAME> <NODE INTERFACE>** .

|**Case**|**Connection**|**A-End values**|**Z-End values**|
|---|---|---|---|
|**1**|RAN → MW (internal)|RAN default: PORT TYPE GETH, SLOT 0, PORT 1|MW node on the RAN site; PORT TYPE of the matched MW port (GETH / ETH / FETH / SFP); slot and port index of the port matched per 9.10.6.4|
|**2**|RAN → UBR (internal)|RAN default: PORT TYPE GETH, SLOT 0, PORT 1|UBR node on the RAN site; any UBR port type carrying a VLAN; slot and port index per 9.10.6.5|
|**3**|RAN → FTTH (internal)|RAN default: PORT TYPE SFP, SLOT 0, PORT 1|FTTH default: PORT TYPE SFP, SLOT 0, PORT 2|
|**4**|RAN → Wireline (internal)|Node name as per RAN IP Report; if no interface data, default SFP, SLOT 0, PORT 1|Node Interface from the Wireline IP_VLAN Report (Node Interface column) where the RAN-configured VLAN is matched|

|**Case**|**Connection**|**A-End values**|**Z-End values**|
|**5**|UBR → Wireline|UBR default: GETH, SLOT 0, PORT 2 (actual values take precedence where available)|Node Interface from the Wireline IP_VLAN Report where the RAN-configured VLAN is matched under VLAN ID|
|**6**|FTTH → Wireline|TXN Link ID from the Link Name column of the Wireline Link Report; FTTH node name from NODE B NAME of the FTTH Link Report|If no link exists, default:**<FTTH NODE** **NAME>_SFP - <WIRELINE NODE** **NAME>_SFP**|
|**7**|MW → Wireline|MW port from the MW Port Report where the RAN service VLAN (and the VLANs of MW-dependent RAN sites) is present in VLAN TRUNK; port type ETH / FETH / GETH / SFP, priority SFP → FETH → GETH → ETH|Search Site ID, then VLAN ID, in the Wireline IP_VLAN Report; take NODE NAME and Node Interface. If no actual interface is available, use "Wireline Cloud"|
|**8**|MW → MW (collocated, different node IDs)|MW Port Report of the node receiving the RAN VLAN; port type ETH / GETH / FETH / SFP matching the Z-End port type with the highest VLAN match %; blank → GETH|MW Port Report of the collocated MW node carrying the RAN-configured VLAN towards the Wireline direction|
|**9**|UBR → MW (collocated)|UBR Port Report of the node receiving the RAN VLAN; port type ETH / GETH / FETH / SFP matching the Z-End port type with the highest VLAN match %; blank → GETH|MW Port Report where the RAN-configured VLAN is present on the MW interface with the TXN link towards the Wireline direction|

**Note:** For all internal links Site A and Site B are the same site. MW → MW and UBR → MW internal links are created when a service route arrives on one node and continues towards the Wireline site through another collocated node; the pairing is chosen by the VLAN Match % logic used for the RAN → MW connection.

#### 9.10.11.2 External Links (A-End and Z-End on different sites)

|**Case**|**Connection**|**TXN Link ID Rule**|
|---|---|---|
|**1**|MW → MW|Take**Link ID**from the MW Link Report for the identified external link. Ensure the Link ID matches the validated connectivity between the two nodes; where several links exist, choose the one corresponding to the validated connection.|
|**2**|UBR → UBR|Take**Transmission Link ID**from the UBR Link Report for the identified external link.|
|**3**|FTTH → FTTH|Build from the FTTH Link Report (Node A ID, Node A Interface, Node B ID, Node B Interface):**<SITE A NODE NAME> <NODE A INTERFACE> _ <SITE B NODE NAME>** **<NODE B INTERFACE>**.|
|**4**|L2 → AGW (L3)|Take the**Link Name**from the Wireline Link Report. If no link exists between L2 and L3:**<L2** **NODE NAME>_Wireline_Cloud - <L3 NODE NAME>_Cloud_IP**.|
|**5**|AGW (L3) → Core|Default link:**<L3 / AGW NODE NAME>_IPCloud - <DESTINATION NODE** **NAME>_IPCloud**.|

### 9.10.12 Site Location (Latitude / Longitude) Logic

|**Rule**|**Logic**|
|---|---|
|**1. Extraction**|Match the Site ID of the source report with the Site ID column of the Site Report and take the LATITUDE and LONGITUDE values of the matched Site ID.|
|**2. A-End location**|Match the A-End Site ID with the Site Report and retrieve its LATITUDE and LONGITUDE.|
|**3. Z-End location**|Match the Z-End Site ID with the Site Report and retrieve its LATITUDE and LONGITUDE.|
|**4. Default values**|If LATITUDE / LONGITUDE are not available in the Site Report, use the values in the "Default LATITUDE_LONGITUDE" sheet. Defaults applyto all Site IDs except Core sites.|

|**Rule**|**Logic**|
|---|---|
|**5. Core sites**|Default LATITUDE and LONGITUDE values shall not be applied to Core Site IDs.|
### 9.10.13 Circuit Label (L3)
The **CIRCUIT LABEL (L3)** is taken from the**L3 Circuit ID**column of the Wireline IP_VLAN Report.|
**Primary matching**
|1.|Take the**GW IP**and**VLAN**of the service from the stitching report and look them up in the**WAN IP**and **VLAN ID**columns of the IP_VLAN Report; both must be in the same row (either column may hold multiple IPs / VLANs).|
|2. 3.|If a matching row is found, take its**L3 Circuit ID**and populate CIRCUIT LABEL (L3). If the AGW was found through a GW-IP-only match (VLAN not matched), take CIRCUIT LABEL (L3) by matching the GW IP only and ignore the VLAN.|
**Special case (overrides Primary when its conditions are met)**
Applies to a **Direct Aggregator**(AGW found by the stitching logic with no L2 / Access node) where the Wireline Report shows the AGW node with**TIER = T5**(and Manufacturer = ECI)**or Node Domain = CSR**:|
|1. 2.|Search the identified Wireline node name and the service VLAN (from the RAN IP data) in the**Node** **Name**and**VLAN ID**columns of the Wireline IP_VLAN Report; the GW IP must**not**match WAN IP in the same row. If all conditions are met, take the**L2 Circuit**value of the matched row as CIRCUIT LABEL (L3).|
**Fallback (only when Primary matching fails)**
|1. 2.|Take the**L2VPNID_Name**from the row where the GW IP matches (with or without the VLAN, as per the AGW logic). Search this L2VPNID_Name again in the same report for a row where the GW IP is**not**under WAN IP and the VLAN is under**SVLAN**.|
|3.|Take the**L2 Circuit ID**of that row as CIRCUIT LABEL (L3).|
**AGW interface and AGW name update (Special case and Fallback)**
|• •|Update the AGW interface in the stitching report (A-End or Z-End interface, and the interface embedded in the Link ID) from the**Physical Interface**column of the same row where the circuit label was found; if Physical Interface is blank or "--", use**Node Interface**. For the Fallback case, also update the AGW node name from the**Node NAME**column of that row.|
**Multiple matching entries**
|•|Ignore entries whose Physical Interface is "dummy" or "lag"; prefer the entry with a numerical value after "Port=".|
|•|If the matched circuit labels differ, populate all unique values; if they are identical, populate a single value. Duplicate labels are never repeated.|
### 9.10.14 Circuit Label (L2)
The **CIRCUIT LABEL (L2)** is taken from the**L2 Circuit**column of the Wireline IP_VLAN Report.|
|1.|Take the Access POP (L2) Wireline**NODE NAME**and**VLAN**from the stitching report, per the L2 identification logic.|

2. Search them in the **Node Name** and **VLAN** columns of the Wireline IP_VLAN Report (the VLAN column may hold multiple values). The GW IP must **not** match WAN IP in the same row.

3. If node name and VLAN match in the same row, populate CIRCUIT LABEL (L2) with the **L2 Circuit** value.

4. If no Wireline node + VLAN combination is found, CIRCUIT LABEL (L2) is left empty.

Multiple matching entries are handled exactly as for the L3 label: ignore "dummy" / "lag" interfaces, prefer numeric

"Port=" interfaces, populate all unique labels and never repeat duplicates.

### 9.10.15 AI Audit Engine — Gap Detection & Auto-Suggestion

The AI Audit Engine runs after each stitching pass. It inspects every service record with an incomplete stitching chain, classifies the gap type, evaluates the available evidence, and generates a structured auto-suggestion with a confidence score. Results are published in the AI Audit Dashboard alongside the main stitching report. _9.10.15.1 Audit Gap Types & Detection Logic_

|**Gap Type**|**Detection Condition**|**Evidence Sources**|**Auto-Suggestion**|
|---|---|---|---|
|**MISSING RAN →** **TX**|No MW / UBR / FTTH found at the RAN site or within 100 m|Port Report: free ports with IF frequency but no MW Link entry|Suggest the MW node at the nearest site with a free GETH / FETH / ETH / SFP port carrying the RAN VLAN|
|**MISSING TX HOP**|VLAN absent on an intermediate MW hop port|MW Link Report: link exists but VLAN not on port; IF frequency present = hardware available|Flag the hop as FREE INVENTORY; compare against planning links for this segment|
|**NO L2**|No Wireline node with the RAN VLAN found after the TX chain|Wireline IP_VLAN Report + Wireline Link Report|Find the Wireline node carrying the RAN VLAN and connected (directly or via TX link) to the node whose IP matches the RAN Gateway IP; that AGW identifies the L2|
|**L2 → AGW** **MISSING**|No Wireline TX link between the L2 POP and the AGW L3 POP|Wireline Link Report: no link between the L2 site and the GW- IP-carrying site|Default cloud connection created; flagged for planning- data comparison|
|**AGW L3 → CORE** **ABSENT**|No Wireline TX link from the AGW to the Core site|Wireline Link Report: no link to Core IP Report sites|IP Cloud connection created; Core matched from the Core IP Report by DESTINATION NODE IP|
|**VLAN MISMATCH**|Best VLAN probability match below the 70% threshold|Port Report: partial VLAN overlap only|Re-run with a lowered threshold (50%); record the partial match score; flagfor review|

#### 9.10.15.2 AI Audit for Service Stitching — Scope

This methodology establishes connectivity between RAN-located sites and **L2 (Access POP) / L3 (AGW)** nodes where links are missing. AI extracts the Site IDs from the stitching output whose status is **Partial** or **Unresolved** — typically sites lacking MW / UBR links — and analyses the FTTH Link Report, the Planned vs Configured Link Report, the Port Report and the Transmission Node Report (MW / UBR availability at the RAN site). The process is iterative and continues until the path is traced to the L2 / L3 node.

- If a link exists in the FTTH Link Report between the RAN-located site and an FTTH node, AI establishes the connection through the FTTH links until the L2 / L3 is reached.

- Otherwise AI applies CoLoco_PoP identification and then Conditions 1 to 4 below.

- The reports used are inputs 1–11 and 13 of 9.10.4 (the Planned vs Configured Link Report supplies Planned HOP Site A and Planned HOP Site B).

**Report output:** For every condition the report shows all paths identified during stitching from the RAN Site ID to the Core, exactly as in the step-by-step stitching logic (Steps 1–5).

#### 9.10.15.3 Key ID Creation Logic for Free-Port Detection

Key IDs identify free ports on MW transmission nodes. Keys are generated separately from the MW Link Report and the Port Report and then compared.

|**Key**|**Composition**|**Short form for EQUIPMENT /** **NODE TYPE IP-20C, IP-20S, IP-** **50CX, IP-50E, IP-50EX**|
|**MW Key ID 1 (NE ID** **1)**|NE ID 1 _ SITE 1 _ EQUIPMENT 1 MODEL _ VENDOR _ NE1 CABINET INDEX _ NE1 SHELF INDEX _ NE1 SLOT _ NE1 INDEX ON SLOT _ NE1 PORT|NE ID 1 _ SITE 1 _ EQUIPMENT 1 MODEL _ VENDOR|
|**MW Key ID 2 (NE ID** **2)**|NE ID 2 _ SITE 2 _ EQUIPMENT 2 MODEL _ VENDOR _ NE2 CABINET INDEX _ NE2 SHELF INDEX _ NE2 SLOT _ NE2 INDEX ON SLOT_NE2 PORT|NE ID 2 _ SITE 2 _ EQUIPMENT 2 MODEL _ VENDOR|
|**Port Report Key ID**|SITE ID _ NODE ID _ NODE TYPE _ MANUFACTURER _ CABINET INDEX _ SHELF INDEX _ SLOT INDEX _ INDEX ON SLOT _ PORT INDEX|SITE ID _ NODE ID _ NODE TYPE _ MANUFACTURER|

#### Comparison and usage rules

- To find free ports on the far-end site (Site 2), compare MW Key ID 1 and MW Key ID 2 with the Port Report Key ID of the same site: **match → port already in use** ; **no match → port is free (available)** .

- • Links are created **only on free ports / available inventory** . If no free port is available, proceed with Condition 4.

#### 9.10.15.4 Condition A — CoLoco_PoP L2 (Access POP) / CoLoco_PoP L3 (AGW) Identification

For each RAN site, AI first determines whether the RAN site is directly connected to an L2 (Access POP) or to an L3 (AGW). 1. Search the Site ID in the SITE ID column of the RAN IP Report and verify IP Address, VLAN, Plane Type, Technology and Node ID.

- 2. Search the same Site ID in the Wireline Node Report. If not found, proceed to transmission-based discovery (FTTH, then Condition 1). If found, validate the VLAN and Gateway IP / WAN IP information.

- 3. **L2 identification:** site present in the Wireline Node Report but no VLAN and no Gateway IP / WAN IP matched → classify the Wireline node as **CoLoco_AP** (co-located Access POP); continue with AGW (L3) discovery and Core association. Flow: RAN Site → L2 (Access POP) → L3 (AGW) → Core.

- 4. **L3 identification:** VLAN + Gateway IP / WAN IP matched, or only Gateway IP / WAN IP matched → classify the node as **CoLoco_AGW** and proceed directly with Core association. Flow: RAN Site → L3 (AGW) → Core.

- 5. If none of the above is satisfied, proceed to FTTH, Condition 1, 2, 3 or 4 as applicable.

#### 9.10.15.5 Condition 1 — Default L2 Logic for MW / UBR / FTTH Chain

Used where L2 or L3 is not identified after the MW / UBR / FTTH transmission node. The logic identifies the first Wireline node in the transmission path, creates the L2 link from the transmission node to it, and then searches for L3 and Core.

   - Applies when the first Wireline node is reached through a TX link (MW, UBR or FTTH) but no matching VLAN ID — or no VLAN entry at all — exists for it in the Wireline IP_VLAN Report; or when no Wireline node is reached after all service paths are evaluated.

   - Assign **Default_AP** as the L2 (Access POP) Site ID and Node ID in the output so that the case can be stitched; then continue with AGW (L3) discovery and Core association.

   - If Default_AP is created and no AGW (L3) is discovered, AI creates **Default_AGW** and connects Default_AP → Default_AGW → Core.

   - **Default_AP exclusion:** if the AGW (L3) is identified and its Wireline node has **TIER = T5** , **CSR** , or **Node Domain = CEN** , Default_AP is not created because such nodes are not connected through an Access POP. Show the media path from the source RAN site to the AGW found through MW / UBR / FTTH or any AI-suggested path; if no path to the AGW is found, mark the record Partial with the remark **"RANAGW Path not Identified"** .

   - In that case an **Unpredicted Cloud** link (source RAN site → AGW site) is created **only** when no media connectivity to the AGW is found through MW / UBR / FTTH or an AI-suggested path.

**Applicability:** Condition 1 applies only to unresolved cases. Default_AP is declared only when the first Wireline node in the path has an unmatched VLAN and Gateway IP (VLAN and WAN IP values from the RAN IP Report). If the condition is not fulfilled, go to Conditions 2, 3 and 4 as applicable.

#### 9.10.15.6 Condition 2 — Planning and Inventory Matched

Scenario: no MW / UBR media is linked at the RAN site in inventory, but planning and inventory evidence agree. 1. Search the Site ID in the RAN IP Report and verify IP Address, VLAN, Plane Type, Technology and Node ID.

- 2. Search the Site ID in the Wireline Node Report; if not found, the RAN site is not directly connected to Wireline.

- 3. Search the Site ID in the Transmission Node Report with Node Category "MW" and "UBR". If both exist, **MW has first priority** ; UBR is used only if no link is created with MW.

- 4. **MW:** search the Site ID in the Port Report, verify the RAN-configured VLAN on ETH / GETH / FETH / SFP ports (VLAN TRUNK); if the VLAN matches on the far-end site (Site 2), create the link, otherwise check UBR. **UBR:** search the Site ID in the UBR Link Report; if a UBR link matches the far-end site, create the link.

- 5. After the first link, search the Site ID in the LINK NAME column of the MW Link Report (Transmission Link Name for UBR) to obtain the next link, until the L2 / L3 is reached. If no link is found, check the Planned vs Configured Link Report for MW / UBR links of the same site (repeat for each when several exist).

- 6. Validate planned links: match Site IDs on the value before "_" (e.g. NAG6494_MH → NAG6494) under **Planned HOP Site A** or **Planned HOP Site B** , with **Planned HOP NMS STATUS = Unmatched** . Example: link NAG6494–M&G1029 shows that the RAN-collocated MW is planned to connect to M&G1029, so the link RAN-collocated MW → far-end site is created.

- 7. Check the IF-port configuration on both sites: identify free ports with the Key ID rule (9.10.15.3), repeat for each far-end site until the L2 / L3 is reached, and match the RAN-configured VLANs on IF / ETH / GETH / FETH / SFP ports (VLAN TRUNK).

- 8. When all VLAN parameters match, validate the TX frequency of one site against the RX frequency of the connected site (and vice versa). If frequencies do not match, still create the link with the remark **"Link Identified but Frequency Not Matched"** .

- 9. Continue through all far-end nodes until a site present in the Wireline Node Report (Site ID column) is reached.

#### 9.10.15.7 Condition 3 — Planning Available, Inventory Mismatched

Scenario: the RAN-located site is present in the Planned vs Configured Link Report, but the VLAN is not present in the VLAN TRUNK column of the Port Report. **Case 1 — multiple far-end sites, VLAN not matched** • Apply the Key ID rule to all far-end sites and select those with free ports as reference nodes. • For each reference node, check the RAN_Configured_VLAN in the Port Report, or identify further free ports on the next far-end site.

- • If the VLAN is found, create the link on the planned sites with Node ID **"MW Inferred"** on both ends; if not, continue with Condition 4 (geo-based fallback) until the L2 / L3 is identified.

- **Case 2 — multiple far-end sites carrying the RAN_Configured_VLAN** 1. List all far-end sites (from the Planned vs Configured Link Report or traversal) and filter Port Report ports of type IF / ETH / GETH / FETH / SFP whose VLAN TRUNK contains the RAN_Configured_VLAN.

- 2. Validate port availability with the Key ID rule — keep VLAN-matching ports and free ports. 3. Select the best candidate by priority: (1) distance — nearest node (latitude / longitude); (2) port availability — more free ports; (3) VLAN quality — exact match over partial / multiple VLAN trunk; (4) node type — closer to L2 / L3; (5) operational status — Active / Up ports.

- 4. Create the link RAN site → selected far-end site with the status **"Multiple far-end site (Site 2) with VLAN Match - Link Created with Best Candidate based on Priority"** .

   5. Continue from the selected far-end site, repeating validation until the L2 / L3 node is identified; this avoids duplicate or incorrect link creation.

#### Inventory mismatch handling

- When planning data exists but there is no VLAN match in VLAN TRUNK or no free port in the Port Report, the link cannot be validated from port data. Create the link from the planning data with the remark **"Link Created as per Planning; Inventory Mismatch (No VLAN match / No Free Port Found)"** .

- • Continue tracing the next far-end site through the Planned vs Configured Link Report, applying Conditions 1–4 for any missing link, until the Wireline node / POP / AGW is identified.

- **Key outcome:** even where physical evidence is missing in the Port Report, the connection is established from planning data but clearly flagged as an inventory mismatch to highlight the data inconsistency.

#### 9.10.15.8 Condition 4 — Planning and Inventory Both Missing (Geo-Based Mapping)

   1. **Input check:** planning data for the RAN site is not in the Planned vs Configured Link Report **and** port data is not in the Port Report → proceed with geo-based mapping.

   2. **Primary data source:** take LATITUDE and LONGITUDE of the RAN site from the RAN IP Report. 3. **6 km search:** identify all nodes / sites within a 6 km radius and prioritise the nearest node carrying the RAN_Configured_VLAN (0 km = highest priority).

   4. **Port validation:** for every site within the radius, search the Site ID in the Port Report and match VLAN TRUNK against the RAN_Configured_VLAN.

   5. **Port type validation:** if the VLAN matches on an ETH / GETH / FETH / SFP port, create the link from the RAN site to the identified site and on to the L2 / L3 (if L2 or L3 is not identified, apply Condition 1 up to the Core). Remark: **"Link Created as per GEO Location Mapping using 6KM radius"** .

   6. **10 km fallback:** if no VLAN match is found within 6 km, expand to 10 km and repeat the same steps. Remark: **"Link Created as per GEO Location Mapping using 10KM radius"** .

   7. **Final outcome:** if no match is found within 10 km, mark **No Link Identified using GEO Mapping Rule** **(Unstitched)** with the remark **"No Matching VLAN found within 10KM radius (Unstitched)"** .

|**Distance Range**|**6 km Search Priority**|**10 km Search Priority**|
|---|---|---|
|**0 – 2 km**|High|Very High|
|**> 2 – 4 km**|Medium|High|
|**> 4 – 6 km**|Low|Medium|
|**> 6 – 8 km**|—|Low|
|**> 8 – 10 km**|—|Very Low|

#### 9.10.15.9 Free-Port Selection Logic (Internal Link, AI-Inferred Case)

   - **RAN → MW / UBR connection:** first search for an available **SFP / FETH / GETH / ETH** port in the MW / UBR inventory; if no SFP / FETH / GETH port is available, use the **GETH** port for the AI-inferred case.

   - • Where no free SFP / FETH / GETH / ETH port exists for the internal connection, create **"Infered_MW"** as the Node ID with default interface **GETH** for the respective Site ID.

   - The same free-port selection applies when the MW node connects to an Access POP, AGW or Aggregator (AGGR) node.

#### 9.10.15.10 Free Inventory Audit

Free inventory is an MW node with at least one port carrying an IF frequency (active radio hardware) but no corresponding entry in the MW Link Report for that port — unconnected hardware that could resolve a missing TX link.

1. For each RAN site with a MISSING RAN → TX or MISSING TX HOP flag, collect all MW node sites (Node Category "MW") between the RAN site and the identified L2 POP site.

2. For each candidate MW site, check the Port Report for ports with IF Frequency ≠ null that are not present as SITE 1 or SITE 2 in the MW Link Report.

3. Flag these ports as **FREE INVENTORY** — physically available MW hardware with no registered link.

4. Compare free-inventory sites with planning links. If a planning link exists between the RAN site and the free-inventory site, auto-suggest creating the MW link with a confidence score based on the planning evidence.

5. Publish the **FREE_INVENTORY_FOUND** flag with MW node ID, site, port, IF frequency, nearest RAN site, distance and the planning-link reference if available.

|**Evidence**|**Suggestion Confidence**|
|---|---|
|**Free inventory + planning link**|High — score 75–85|
|**Free inventory without planning link**|Medium — score 40–55|
|**Neither**|Low — cloud fallback, score 30|

### 9.10.16 Distance Calculation — Haver sine Formula

Proximity (100 m) and geo-based (6 km / 10 km) searches use the great-circle distance between two latitude / longitude points, computed with the Haver sine formula. It accounts for the Earth's curvature and is the industry standard for short-to-medium range calculations.

|**Symbol**|**Meaning**|
|---|---|
|**φ**₁**, φ**₂|Latitudes of point 1 and point 2 (radians); latitude range −90° to +90°|
|**λ**₁**, λ**₂|Longitudes ofpoint 1 andpoint 2(radians);longitude range −180° to +180°|
|**Δφ, Δλ**|φ₂− φ₁and λ₂− λ₁(radians); radians = degrees × (π / 180)|
|**R**|Earth mean radius ≈ 6,371,000 m(6,371 km,WGS-84)|
|**a**|Intermediate value: a = sin²(Δφ/2) + cos(φ₁) × cos(φ₂) × sin²(Δλ/2)|
|**c**|Central angle: c = 2 × atan2(√a,√(1 − a))|
|**d**|Distance: d = R × c (metres if R is in metres)|

**Worked example — Point A (26.748278, 94.216192) to Point B (26.757085, 94.221577)**

|**Step**|**Expression**|**Value**|
|---|---|---|
|**1**|φ₁/ φ₂(rad)|0.46684552 / 0.46699923|
|**1**|λ₁/ λ₂ (rad)|1.64438276 / 1.64447675|
|**1**|Δφ / Δλ (rad)|0.0001537111 / 0.0000939860|
|**2**|sin²(Δφ/2)|0.0000000059068|
|**2**|cos(φ₁) × cos(φ₂)|0.8929924705 × 0.8929232790|
|**2**|sin²(Δλ/2)|0.0000000022083|
|**2**|a|0.000000007668|
|**3**|√a / √(1 − a)|0.0000875651 / 0.9999999962|
|**3**|c = 2 × atan2(√a, √(1 − a))|0.0001751303 rad|
|**4**|d = R × c|1,115.755 m = 1.115755 km = 0.693298 mi; bearing A → B ≈ 28.63° (north-east)|

|**Method**|**Accuracy**|**Best Use**|
|---|---|---|
|**Haver sine**|~0.3% error (sphere assumption; Earth is an oblate spheroid)|General / lightweight — used by NETIQ|
|**Vincenty**|~0.5 mm error|High-precisiongeodesy|
|**Flat-Earth**|Low beyond a few km|Tiny local areas only|

### 9.10.17 Confidence Score Methodology

Every stitched service receives a composite confidence score (0–100), calculated as the sum of its per-segment scores. The score drives the stitching-status classification and audit prioritisation.

|**Category**|**Segment**|**Condition**|**Max**|**Assigned**|
|---|---|---|---|---|
|**TX Discovery**|RAN → MW|VLAN 100% match on ETH / GETH / FETH / SFP|15|15|
|**TX Discovery**|RAN → MW|VLANprobabilitymatch|15|10|
|**TX Discovery**|RAN → MW|No TX / Cloud / Unresolved|15|0|
|**TX Discovery**|RAN → UBR|Parent UBR identified|5|5|
|**TX Discovery**|UBR → MW|VLAN path verified on MW|5|5|
|**TX Discovery**|RAN → FTTH|FTTH co-location identified|15|15|
|**TX Discovery**|RAN → Wireline|Direct Wireline connection|25|25|
|**L2 Classification (L2 only)**|L2|VLAN found on first Wireline node (direct / via MW / UBR / FTTH)|25|25|
|**L2 Classification (L2 only)**|L2|VLAN not found but path exists|25|15|
|**L2 Classification(L2 only)**|L2|L2 unresolved|25|0|
|**AGW (L2 + L3)**|Direct RAN|GW IP + VLAN match|50|50|
|**AGW(L2 + L3)**|Direct RAN|OnlyGW IP match|50|45|
|**AGW (L2 + L3)**|Via MW / UBR / FTTH|GW IP + VLAN match|50|50|
|**AGW (L2 + L3)**|Via MW / UBR / FTTH|Only GW IP match|50|45|
|**AGW (L3 only)**|L3 fallback|GW IP + VLAN via TX from L2 POP|25|25|
|**AGW(L3 only)**|L3 fallback|OnlyGW IP match(via MW / UBR / FTTH)|25|20|
|**AGW (L3 only)**|L3 fallback|GW IP via Cloud|25|15|
|**AGW(L3 only)**|L3 fallback|No GW IP match|25|0|

|**Category**||**Segment**|**Condition**|**Max**|**Assigned**|
|**Core Node**||Core|Physical TX link to Core|25|25|
|**Core Node**||Core|IP Cloud match(Core IP Report)|20|20|
|**Core Node**||Core|Core not identified|20|0|
|**MW Hop Chain**||MW|All hops VLAN-verified|10|10|
|**MW Hop Chain**||MW|All hops non-VLAN but continuous|10|8|
|**MW Hop Chain**||MW|Missing/partial hops|10|5|
|**UBR Chain**||UBR|Complete up to Wireline|5|5|
|**FTTH Chain**||FTTH|Complete upto Wireline|10|10|

|**Status**|**Score Range**|**Meaning**|
|---|---|---|
|**STITCHED**|≥ 80|All major segments resolved from NMS data with confirmed evidence|
|**PARTIAL**|70 – 79|Some segments resolved;at least one gap filled bycloud or suggestion|
|**SUGGESTED**|30 – 69|AI-inferred path; TX_SUGGESTION_FLAG = Y; requires field confirmation|
|**UNRESOLVED**|< 30|Critical gaps: the service path cannot be traced beyond the last confirmed segment|

### 9.10.18 Suggested Enhancements — Awaiting Confirmation

The following enhancements were identified during solution design and await scope confirmation; items marked (*) are recommended as high value.

|**#**|**Enhancement**|**Value Delivered**|**Status**|
|---|---|---|---|
|**1 ***|Auto-healing: promote AI-suggested links to draft link records in NETIQ on free-inventory confirmation plus planning-link evidence|Reduces manual link-creation effort by ~60% for audited gaps|Recommended|
|**2 ***|Multi-circle rollout dashboard: stitching coverage % per circle in one consolidated view with drill-down|Lets the operator prioritise data-quality fixesper circle|Recommended|
|**3**|REST API integration: expose stitching results via REST endpoints for OSS / BSS consumption|Enables downstream automation and impact-analysis tools|Optional|
|**4**|Historical delta tracking: compare two stitching snapshots for new gaps, resolved links or changed scores|Root-cause analysis of stitching degradation|Optional|
|**5 ***|Planning link comparison module: overlay planned links on confirmed NMS links to auto-detect missing deployments|Closes the free-inventory audit loop with structured planning evidence|Recommended|
|**6**|Mobile app view: simplified map and service-status view for field engineers|Faster on-site audit resolution|Nice to have|

### 9.10.19 Consolidation Notes

The following editorial normalisations were applied while consolidating the source design into this document; no rule was changed. Items 4 and 6 should be confirmed by the stitching rule owners.

- **# Normalisation**

- **1** Section numbering of the source was garbled (e.g. "4.3 Step 3.1", repeated "Case 3", change-history S.No 11 used twice); headings and change entries are renumbered sequentially here.

- **2** The source states thirteen input reports but tabulates twelve; the Planned vs Configured Link Report (used by the AI audit) is listed as the thirteenth.

|**#**|**Normalisation**|
|**3**|FTTH hop chain referenced "Step 4.2.3 — UBR identification" for the parent FTTH node; corrected to the FTTH fallback step.|
|**4**|MW → Wireline port priority appears both as SFP → FETH → GETH → ETH and as SFP → GETH → FETH → ETH;SFP → FETH → GETH → ETH(stated three times)is used. Confirm with rule owners.|
|**5**|Status bands overlapped (SUGGESTED < 70 and UNRESOLVED < 30); expressed as SUGGESTED 30–69 and UNRESOLVED < 30.|
|**6**|Condition 4 takes coordinates from the RAN IP Report while the Site Location logic uses the Site Report; both are retained as written. Confirm the single source forgeo search.|
|**7**|The sample output carried a spreadsheet error (#NAME?) in FLAG and a repeated sequence number; corrected to "N" and a continuous sequence. The struck-out PORT TYPE row is removed per change 14.|
|**8**|The Haver sine worked example omitted sin² values;theywere recomputed(result unchanged at 1,115.755 m).|
|**AI/M** degr sugg|**L audits:**Beyond Site / Node / Cell inference, the AI Intelligence (BETA) dashboards apply AI/ML to eight audits - aded links, frequency deviation, missing-parameter prediction, duplicate resolution, baseline deviation, Cell-to-RU estion, 5G upgrade readiness and GPS suggestion - specified in**§18.5**.|

# 10 Data Architecture & Data Model

This section defines the data the platform manages, how it is structured, and how it flows through its lifecycle. The field-level schema for each report is in Section 15.

## 10.1 Common Data Model

Regardless of source vendor or domain, discovered data is normalised into a consistent set of entities:

|**Entity**|**Description**|**Key domains**|
|---|---|---|
|**Site**|Physical location anchoring nodes, cells and hardware.|All|
|**Node**|A network element (BTS / eNodeB / gNodeB / SRAN / transport node).|RAN, Transport, FTTH, Wireline|
|**Cell**|A radio cell carried by a node (2G / 4G / 5G).|RAN|
|**Hardware**|Physical hardware / cabinet items with serial numbers.|All|
|**Link**|A connection between elements (MW / UBR / fibre / wireline).|Transport, FTTH, Wireline|
|**Port**|Aphysical connection point on a node.|Transport,FTTH,Wireline|
|**IP / VLAN**|Addressing and logical segmentation.|RAN, Transport, Wireline|
|**Stitched Path**|An end-to-end resolved service path across domains.|Topology|

## 10.2 Data Flow & Lifecycle

6. Collect CM dumps from each domain on a schedule.

7. Parse and normalise into the common model.

8. Validate mandatory fields, types and ranges.

9. Load via idempotent upsert on natural keys, with insert / update time stamps.

10. Audit against validation, duplicate and mapping rules.

11. Stitch elements into end-to-end paths and publish to the UI.

## 10.3 Data Quality Framework

Data quality is enforced continuously through three audit families - Validation (completeness and correctness), Duplicate (uniqueness) and Mapping (relationship correctness) - each finding carrying a severity and enough context to act. Findings feed both the audit reports and the dashboard anomaly insights.

## 10.4 Data Retention & Archival

Each ingestion cycle is retained to support trend and historical analysis, and elements that age out of the live inventory are preserved in the Deleted Reports view. Retention is governed by a configurable policy; the configured retention window for the deployment is recorded here.

## 10.5 Logical Data Dictionary

The common model is implemented as a set of related entities. Indicative key attributes per entity are below; the field-level report schema is defined in Section 15.

|**Entity**|**Indicative key attributes**|
|---|---|
|**Site**|Site ID, circle, name, latitude / longitude, source, status.|

|**Entity**|**Indicative key attributes**|
|**Node**|Node ID,type(BTS / eNodeB /gNodeB / SRAN),vendor,site ID,IP,source,time stamps.|
|**Cell**|Cell ID / CGI, technology (2G / 4G / 5G), parent node, PCI / TAC / EARFCN, duplex.|
|**Hardware**|Serial number,model,type, parent node / cabinet,source.|
|**Link**|Link ID, type (MW / UBR / fibre / wireline), A / Z endpoints, capacity, modulation.|
|**Port**|Port ID, parent node,type,status.|
|**IP / VLAN**|Address / VLAN ID, plane, parent element, source.|
|**Stitched Path**|Path ID,member sites / elements,stitch state,stitch score.|

## 10.6 Keys, Relationships & Integrity

- Every record carries a natural key (node / cell / serial / link identifier) used for idempotent upsert and deduplication.

- Cells reference their parent node; hardware references its node / cabinet; links reference their endpoint sites - forming the relationships the Mapping audits verify.

- Referential consistency is enforced through the audit families rather than hard database constraints, so imperfect source data is surfaced as findings instead of being rejected wholesale.

## 10.7 Indexing, Partitioning & Performance

Large datasets (for example the Wireline logical inventory, in the order of millions of rows) are served through server-side filtering and pagination, supported by indexing on the common query dimensions - circle, vendor, domain, element type and natural key - so report responsiveness stays independent of total table size.

## 10.8 Data Lineage & Provenance

Each record stores its originating source (NMS / EMS), site source (Cell / Node / Both / Manual) and insert / update time stamps. This lineage lets users judge how current and trustworthy a record is, supports delta tracking between cycles, and underpins the Deleted Reports view for aged-out elements.

## 10.9 Delta Import & Inventory Count Model

NETIQ ingests daily CM dumps using a delta-import approach. Instead of reloading the entire inventory on every cycle, the platform compares each day’s dump against the previously discovered values and processes only what has changed. This materially improves ingestion performance and reduces import time, while still maintaining a complete and current inventory.

### 10.9.1 How Delta Import Works

12. The day’s CM dump is collected, parsed and normalised into the common data model.

13. Each record is compared against the last known state (the previous cycle) on its natural key.

14. Records new to today’s dump are inserted; records whose values changed are updated (the delta); records present and unchanged are retained as available; and records that were present previously but are absent today are marked as removed.

15. Only the new, updated and removed deltas are written, so processing volume and import time scale with the size of the change set rather than the full inventory.

### 10.9.2 Inventory Count Model

Every inventory and audit view reports the following counts, computed each cycle by the delta-import engine:

|**Count**|**Definition**|
|---|---|
|**Total Count**|Sum of New + Updated + Available inventory in the dump - the full current inventory for that element type.|
|**New Count**|Inventory discovered for the first time in today’s dump.|
|**Updated Count**|Delta changes observed in today’s dump compared to the last discovered values.|
|**Remove Count**|Inventory that was available in the previous dumpbut is not present in today’s dump.|

**Note:** Available inventory denotes records present in both the previous and current dump with no change; it is counted within the Total but is not separately processed, which is the source of the performance gain.

### 10.9.3 Benefits

- Faster imports and reduced import time, since only the daily change set is processed.

- Lower processing and storage load per cycle.

- Accurate day-over-day change tracking (New / Updated / Removed) that feeds the audits, dashboards and trend analysis.

- A complete, current inventory is maintained without full reloads, using idempotent upsert on natural keys.

**Note:** These counts are surfaced to users on the dashboards and in the inventory and audit reports; their on-screen meaning is described in the NETIQ User Manual & Operations Guide.

# 11 Integration & Interface Specifications

## 11.1 Inbound Interfaces - CM Dump Collection

The primary interface is the periodic collection of CM dumps from each domain’s source system. Collection is per domain and may run on different cadences.

|**Domain**|**Typical source(NMS / EMS)**|**Method**|**Frequency**|
|---|---|---|---|
|**RAN**|Vendor RAN NMS / OSS exports|Scheduled file collection|Per cycle (e.g. daily)|
|**Microwave / UBR**|Microwave / UBR NMS exports|Scheduled file collection|Per cycle|
|**Transport**|Transport NMS / EMS exports|Scheduled file collection|Per cycle|
|**FTTH**|FTTH management-system exports|Scheduled file collection|Per cycle|
|**Wireline**|Wireline / fixed-line system exports|Scheduled file collection|Per cycle|

**To confirm:** Actual source-system names, file formats, transport mechanism (share / SFTP / API) and exact schedules are deployment-specific and must be confirmed with each domain owner.

## 11.2 Outbound Interfaces - Reporting & Export

Every inventory and audit report can be exported to Excel or CSV on demand, honouring the active filters and column selection. Exports are read-only and do not modify the underlying data.

## 11.3 Interface Assumptions

- Source exports are complete and consistent for each collection cycle.

- Natural keys (node / cell / serial / link identifiers) are present to support idempotent loading.

- Connectivity and credentials to each source are provisioned and stable.

## 11.4 Per-Domain Ingestion Specifications

Each domain is ingested by a dedicated parser profile. Source systems, formats and key fields are confirmed per deployment; the structure below is the implementation pattern.

|**Domain**|**Source(NMS / EMS)**|**Typical input**|**Key identifiers parsed**|
|---|---|---|---|
|**RAN**|Vendor RAN OSS / NMS exports|CM dumps (per vendor format)|Node ID, Cell ID / CGI, PCI, TAC, EARFCN, serials, IP|
|**MW / UBR**|Microwave / UBR NMS exports|Link & node exports|Link ID, node ID, capacity, modulation, IP / VLAN|
|**Transport**|Transport NMS / EMS exports|Site / node / port / link exports|Site ID, node ID, port, VLAN, planned- vs-config keys|
|**FTTH**|FTTH management exports|Node / link /port exports|Node ID,link ID, port ID|
|**Wireline**|Wireline / fixed-line exports|Node / logical / VLAN / link exports|Node ID, logical-resource ID, VLAN, link ID|

## 11.5 File Handling & Reject Management

- Inputs may arrive as flat files or archives; archives are unpacked before parsing.

- Rows failing validation are written to a reject store with a reason code and the source reference, never silently dropped.

- A per-cycle ingestion summary records files processed, records loaded and records rejected per domain for monitoring and reconciliation.

## 11.6 Output & Export Implementation

All inventory and audit grids expose Excel and CSV export. Exports are generated server-side from the currently filtered, sorted result set, so the output matches the on-screen view exactly and remains read-only with respect to the source data.

# 12 Functionality List (Delivered Scope)

The following functional capabilities will be delivered by the NETIQ platform:

#### NMS Discovery & Tracking:

- Discover all NMS at GJ and UW Circle levels, including IP, Name, and Vendor information.

- Identify Total, Updated, and New NMS in each discovery cycle.

- Highlight shared NMS (serving multiple circles) and detect reduced dump sizes.

- Provide a PAN India summary dashboard with Circle-wise breakdown.

#### Hierarchical Inventory Reporting:

- Map the Site → Node → Cell hierarchy under each NMS.

- Provide counts at NMS and Circle levels with drill-down reporting.

- Flag reduced or deviated counts in dashboards and reports.

- Generate export able audit reports with count comparisons.

#### Element Counts & Distribution:

- Report Site ID Count, Node Count, Technology Count (eNodeB/gNodeB/SRANBs), and Cell Count (4G & 5G) at all hierarchy levels.

- Provide Vendor split (Ericsson/Nokia) and Technology split (4G/5G).

- Visualize data through Pie/Bar charts for Vendor/Technology distribution.

#### Consistency & Audit Validation:

- Perform aggregation checks: NMS → Circle → PAN India must match.

- Validate parameters (PCI, TAC, EARFCN, etc.) on a daily basis.

- Detect missing configurations: GPS, IP, VLAN, Gateway, etc.

- Generate audit reports detailing the location and nature of mismatches.

#### Hardware & Physical Audit:

- Validate Cabinet, Board, Serial Number, and Hardware Version data.

- Highlight missing or duplicate boards and cabinets.

#### Data Integrity & Compliance:

- Detect duplicate Node IDs, Node Names, Cell IDs, Cell Names, IPs, and VLANs.

- Flag orphan elements — Cells without Nodes, Boards without Nodes, etc.

• Validate Site ID matching across Node and Cell levels.

- **Audit Scoring Dashboard:** • Calculate compliance scores per Circle and PAN India. • Compute Match %, Severity Index, and Confidence Index. • Provide unified dashboard views for Normal Reporting and Audit Reporting.

#### E2E RAN Service Stitching & AI Audit:

- Stitch every RAN IP service (4G / 5G, UP / CP / MP) end-to-end: RAN → MW / UBR / FTTH → L2 (Access POP) → AGW (L3) → Core, using VLAN-group probability matching (§9.10).

- Generate TXN Link IDs, site coordinates and L2 / L3 circuit labels for every hop; publish the E2E Service Stitching Report (§15.9).

- Run the AI Audit Engine on Partial / Unresolved services — CoLoco_PoP, Default L2, planning vs inventory, Key ID free-port and 6 km / 10 km geo rules — with confidence-scored suggestions.

- • Score each service 0–100 (Stitched / Partial / Suggested / Unresolved) and publish the Service Stitching data-quality KPI dashboard (§18.4).

**AI Intelligence (AI/ML Audits) & Change Tracking:**

- Degraded Link Audit and Frequency Deviation (Planned vs Configured) for MW / UBR links (§18.5.118.5.2).

- Missing Parameter Prediction, Duplicate Node & Cell Resolution and Baseline Parameter Audit for RAN (§18.5.3-18.5.5).

- Cell-to-RU Mapping Suggestion, 5G Upgrade Readiness and GPS Suggestion with confidence and source evidence (§18.5.6-18.5.8).

- Node & Cell Technology / ID / Name change tracking between cycles (§18.6) and context-aware Smart Filter prompts (§18.7).

# 13 Functional Requirement Document (FRD) — RAN

## 13.1 Reference Mapping Documents

To ensure flexibility and consistency, NETIQ uses the following external reference documents for discovery and validation:

- Ericsson Attributes and Mapping Document: Defines class-to-attribute relationships, discovery rules, and hierarchy logic for Ericsson network elements (e.g., mapping of MeContext → EUtranCellFDD/TDD → Attribute: PCI, TAC, EARFCN).

- Nokia Attributes and Mapping Document: Defines class-to-attribute relationships, discovery rules, and hierarchy logic for Nokia network elements (e.g., mapping of MRBTS/LNBTS → LNCEL/NRCELL → Attribute: Admin State, GPS, Bandwidth).

- Reporting and Attribute Details.xls: A static reference sheet defining report formats, Ericsson and Nokia attribute details, mandatory attributes per Node/Cell, Site ID creation and mapping rules, missing class/attribute check lists, audit severity rules, MCC/MNC-to-Circle mapping, and NMS IP/Name mapping.

_These documents are maintained separately to provide vendor-neutral, configurable logic without requiring code changes. They serve as the single source of truth for discovery and audit consistency and are designed for future scalability to accommodate new vendors or attributes._

## 13.2 RAN Functionality Requirements

The following table summarizes the functional requirements of the NETIQ RAN module:

|**Area**|**Functionality**|
|---|---|
|Site-Level|Validate Site Count (PAN India & Circle), Site→Node→Cell mapping, GPS availability, and Site ID consistency.|

---|
|NMS-Level|Detect and report NMS Count, New/Updated NMS, vendor mapping (Ericsson/Nokia), and shared NMS identification.|
|Node-Level|Validate Node discovery (Node ID, Node Name, IP, VLAN, Cabinet, Technology type), Node availability (new/missing), and Node-to-Cell mapping.|
|Cell-Level|Validate Cell discovery (4G/5G), Cell attributes (Cell ID, TAC, EARFCN/NARFCN, Bandwidth, Admin State, CGI), and Cell-to-Node mapping.|
|Hardware-Level|Audit Cabinets, Boards, Serial Numbers, Product Codes, HW Versions, and Vendor tagging.|
|Attribute Validation|Ensure completeness of critical attributes (TAC, PCI, GPS, Admin State, IP details). Missingor duplicate attributes are flagged.|
|Nomenclature|Enforce Node & Cell naming convention validation. Exceptions handled via static 'Reporting& Attribute Details' sheet.|
|Duplicate & Orphan Detection|Detect duplicate Node/Cell IDs, IPs, VLANs; flag orphan Cells without parent Node or orphan Nodes without Sites.|
|Vendor & Technology Split|Verify Ericsson/Nokia distribution and 4G/5G technology split across PAN India, Circle, and NMS.|
|Aggregation Consistency|Ensure PAN India = sum of Circles = sum of NMS = sum of Nodes/Cells.|

_Site, Node, and Cell data will be distributed based on MCC and MNC values. If any OSS dump contains MCC/MNC values matching different circles per the static reference sheet, the associated cells, nodes, and sites will be routed to the corresponding circle._

## 13.3 INV-01 – NMS Discovery Status (RAN)

The system must detect and present the status of NMS discovery processed at PAN India or Circle level. The following information must be tracked and reported:

- Total NMS Count: All NMS instances identified, including IP, Name, and Vendor.

- Total Updated NMS: NMS instances refreshed in the current discovery cycle.

- Total Non-Updated NMS: NMS where the dump has not been updated for more than 2 days, or where the NMS is marked as 'Deleted' in the static reference sheet.

- Newly Discovered NMS: NMS instances not present in the previous baseline.

NMS Identification Rules:

- Total OSS/NMS Count: Unique NMS IPs listed in the 'Reporting and Attribute Details' reference sheet.

- • Updated NMS: Unique NMS IPs where the dump size exceeds 10 MB and the dump update date is Current Date or Current Date – 1.

- Non-Updated NMS: Unique NMS IPs where the dump size exceeds 10 MB but the dump update date is greater than one day.

- Orphan OSS/NMS: NMS instances with a folder size less than 10 MB or 0 Bytes are excluded from counts.

NMS Detail View — Attributes provided on clicking any NMS count:

#### Attribute

**Lo** **g ic Expected Values**

---|---|
|Circle|Circle name with respect to NMS|AP, BR|
|Vendor|Vendor name with respect to NMS IP from reference sheet|Ericsson|
|NMS IP|IP address of the NMS|10.15.224.1|
|NMS Name|Logical name of NMS from reference sheet|EricENMAP1|
|NMS Last Updated Date|Last date of NMS Dump processed|10-09-2025|
|NMS Current Dump Size|Current date dump size|15 GB|
|NMS Last DumpSize|Dumpsize when last NMS Dump processed|14 GB|

#### Expected Output / Pass Threshold:

- Total OSS/NMS = 100

- Today Updated NMS = 98

- Deleted NMS = 1

- • Non-Updated NMS = 1

_NMS instances with reduced dump sizes must be highlighted in reports and dashboards._

## 13.4 INV-02 – NMS Element Counts (RAN)

The system must display element counts at the PAN India → Circle → Manufacturer → NMS aggregation levels. Element counts are derived exclusively from successfully processed NMS dumps. The following counts must be tracked:

#### Site-Level Counts:

- Total Unique Site ID Count.

- New Site Added.

- Site ID Updated.

- Site ID Discovered with Non-Uniform Nomenclature.

- Site ID with No GPS Detail.

- Site ID Removed.

#### Node-Level Counts:

- Total RAN Node Count.

- New Nodes Added after last processed dump.

- Updated Node Count.

- Missing Node Name Count.

- Non-Uniform Nomenclature Node Count.

- No Cell Mapped Node Count.

- Orphan Node Count.

#### Cell-Level Counts (4G and 5G separately):

- Total Unique Cell ID Count.

- New Cells Added after last processed dump.

- Cell Name Updated (same Cell ID).

- Cell ID Removed.

- Cell ID with Non-Uniform Nomenclature.

- Unique Cell IDs with No EARFCN Assigned.

- Unique Cell IDs with No TAC Assigned.

_All counts must roll up consistently from NMS → Circle → PAN India. Reduced or deviated counts must be flagged in dashboards and reports._

## 13.5 INV-03 – Inventory Audit – Node Type (RAN)

The system must classify different node types and hardware into categories using CM dump attributes, and showcase inventory counts along with anomalies per vendor, NMS, or Circle view. The following anomaly categories must be tracked:

#### Node Model Anomalies:

- Unexpected Model Type (High): Node model not found in the approved model list from the 'Model Type' tab of the static reference sheet.

- Model Mismatch vs Planning (Medium): Node model differs from what was defined in planning/design records.

- Model Count Deviation (Medium): Significant increase/decrease in a node model count compared to historical trends.

- Duplicate Node IDs (High): Same Node ID assigned to two different nodes under the same or different NMS within the same circle.

- Duplicate Node Names (High): Same Node Name assigned to two different nodes with different Node IDs.

#### Cabinet Count Anomalies:

- Missing Cabinet Record (Medium): Boards present but no cabinet entry exists in the inventory.

- Cabinet with No Inventory (Medium): Cabinet entry exists in NMS but parent boards are missing.

- Unknown Cabinet Model (Medium): Cabinet type not matching any known or approved vendor model.

#### Board Count Anomalies:

- Missing Serial Number (High): Board entries without serial numbers for tracking or warranty purposes.

- Duplicate Serial Numbers (High): Same board serial found in two different nodes.

- New Board / Product Code Identified (High): Board model newly identified compared to the previous 10 days of data.

- Orphan Boards (Medium): Board entry exists but has no valid association in the hierarchy.

## 13.6 INV-04 – Parameter Consistency (RAN)

The system must validate the availability, non-availability, new discovery, and update scenarios for all Node/Cell attributes including PCI, EARFCN, TAC, and all attributes defined in the 'Report Format' tab of the 'Reporting and Attribute Details' Excel file. Each parameter is tracked across the following categories:

- Available Count: Total nodes/cells where the attribute value is present.

- Non-Available Count: Total nodes/cells where the attribute value is blank.

- New Discovered Count: Nodes/cells where the attribute was blank in the last processed data but discovered in the current cycle.

- Update Count: Nodes/cells where the attribute had a value in the last cycle and a new value was recorded in the current cycle.

- Remove Count: Nodes/cells where the attribute had a value in the last cycle but is now blank or absent.

- Non-Uniform Count: Nodes/cells where attribute values differ from accepted values.

**Cell-Level Parameter Validation Table:**

|**Attribute**|**Accepted Values**|
|---|---|
|MCC|Values as per MCC MNC sheet matched with Dump. Any new value not matched with MCC MNC sheet will be considered as Non-Uniform.|
|MNC|Values as per MCC MNC sheet matched with Dump. Any new value not matched will be considered as Non-Uniform.|
|Cell Name|Count based on MO Class; Non-uniform Count will be blank.|
|Cell ID|Count based on MO Class; Non-uniform Count will be blank.|
|TAC|Value must be Integer only; anyother value considered Non-Uniform.|
|EARFCN UL|Value must be Integer only; anyother value considered Non-Uniform.|
|EARFCN DL|Value must be Integer only; anyother value considered Non-Uniform.|
|Bandwidth UL|Value must be Integer only; anyother value considered Non-Uniform.|
|Bandwidth DL|Value must be Integer only; anyother value considered Non-Uniform.|
|Cell Admin Status|Value must be Locked or Unlocked only.|
|Duplex Mode|Value must be FDD or TDD only.|
|RU Model|Count based on MO Class; Non-uniform Count will be blank.|
|RU Serial Number|Count based on MO Class; Non-uniform Count will be blank.|

Node Logical Parameters (IP, Subnet Mask, VLAN) are also validated across C-Plane, U-Plane, and M-Plane separately to ensure transport separation and management reachability.

# 14 Functional Requirement Document (FRD) — MW / UBR

To ensure flexibility, scalability, and consistency in MW NMS inventory discovery and audit, the MW NMS Data Audit solution relies on OEM Dump Discovery. Reference documents drive OEM-specific discovery logic, attribute validation, and hierarchy mapping without requiring code changes.

## 14.1 INV-01 – NMS Discovery Status (MW / UBR)

The system shall identify, process, and present the status of MW/UBR NMS discovery at PAN India and Circle level, based on OEM NMS dumps processed by the discovery platform. The following metrics must be detected and presented:

- Total NMS Count: Total number of MW/UBR NMS instances identified for discovery, along with NMS IP, NMS Name, and OEM.

- Updated NMS Count: Number of NMS instances whose dump files have been refreshed and successfully processed in the current discovery cycle.

- Non-Updated NMS Count: NMS instances whose dump files are available but not refreshed within the defined freshness window.

- Newly Discovered NMS Count: NMS instances detected in the current cycle that were not present in the previous baseline.

**NMS Identification & Classification Rules:**

- Total NMS Identification: Each unique NMS IP listed in the 'Reporting and Attribute Details' reference file is treated as a valid MW/UBR NMS.

- Updated NMS Criteria: Dump size > 10 MB AND dump last modified date = Current Date or Current Date – 1.

- Non-Updated NMS Criteria: Dump size > 10 MB AND dump last modified date is older than Current Date – 1.

- Newly Added NMS: NMS folders that have not been processed previously.

MW/UBR NMS Detail View Attributes:

|**Attribute**|**Description**|**Expected Values**|
|---|---|---|
|Circle|Circle mapped to the NMS|AP, BR|
|Vendor|OEM mapped to the NMS IP|Ericsson, Huawei, Nokia, Ceragon|
|NMS IP|IP address of the NMS|10.15.224.1|
|NMS Name|Logical name of the NMS from reference file|EricENMAP1|
|NMS Last Updated Date|Date on which the last valid NMS dump was processed|10-09-2025|
|NMS Current Dump Size|Dump size for the current discovery cycle|15 GB|
|NMS Last Dump Size|Dump size from the previous successful discovery|14 GB|

Expected Output: Total NMS = 100 | Updated NMS = 98 | Non-Updated = 1 | Newly Discovered = 1

_NMS instances with reduced dump sizes must be highlighted in the dashboard and reports._

## 14.2 INV-02 – NMS Element Counts (MW / UBR)

The system shall compute, validate, and display MW & UBR network element counts at multiple aggregation levels: PAN-India → Circle → Manufacturer → NMS. Element counts are derived exclusively from successfully processed OEM NMS dumps and support trend comparison, anomaly detection, and audit reporting.

#### Site-Level Element Counts:

- Total Unique Site ID Count: Sum of all unique RAN, MW, and UBR derived sites.

- New MW Sites Added: Sites newly discovered compared to the previous dump and not previously in RAN.

- RAN with MW/UBR Sites: Sites present in both RAN and MW/UBR domains.

- Standalone MW Sites: Sites with no RAN node identified, discovered via MW node nomenclature.

- Standalone RAN Sites: Sites where no MW/UBR node is identified but a RAN node is present.

- Deleted Sites: Sites removed due to deletion of the parent node with no mapped inventory.

- Site ID with Non-Uniform Nomenclature: Sites discovered with non-standard or inconsistent naming.

- • Standalone MW Site with No Lat/Long: Sites where no latitude/longitude was identified after validation from RAN GPS and MIDS planning data.

#### Node-Level Element Counts (MW & UBR):

- Total Node Count: Unique MW/UBR Node IDs processed.

- Newly Added Nodes: Nodes in the current dump not present in the previous dump.

- Updated Node Count: Nodes where attributes changed since the last dump.

- Nodes with Non-Uniform Nomenclature: Nodes using non-standard naming conventions.

- Nodes with No Link/Connection Mapping: Nodes without any MW link or connection in the processed dump.

- Orphan Node Count: Nodes present in NMS but lacking physical inventory with logical interface configuration or MW links.

- • Duplicate Nodes: Nodes where Node ID or Node Name are identical with different combinations.

#### Link-Level Element Counts (MW / UBR):

- Total Unique Link Count: Distinct MW/UBR links identified across all NMS dumps.

- Newly Added Links: Links discovered for the first time in the current dump.

- Updated Links: Links present previously but updated in the current dump.

- Modified Links: Links where the Link ID is unchanged but parameters (FrequencyTx, FrequencyRx, FreqBand, Channel Spacing, Modulation, Link Configuration) have changed.

- Degraded RSL Links: Links where Node1 or Node2 Max/Min Rx Power (24-Hour) falls in the range -85 to -100.

- Orphan Links: Links where any one endpoint node or interface is missing.

- Links with No Traffic: Links where no VLAN is identified on any interface.

## 14.3 INV-03 – Inventory Audit – Node Type (MW / UBR)

The system must classify different MW/UBR node types (MW IDU, UBR IDU) using dump attributes and present counts with anomaly details per vendor, NMS, or Circle view. Anomaly categories include:

- Unexpected Model Type (High): Node model not found in the approved model list from the static reference sheet.

- Model Count Deviation (Medium): Significant increase/decrease in node model count compared to historical trend.

- Duplicate Node IDs (High): Same Node ID assigned to two different nodes.

- Duplicate Node Names (High): Same Node Name assigned to two different nodes with different Node IDs.

- Missing Serial Number (High): Board entries without serial numbers.

- Duplicate Serial Numbers (High): Same board serial found in two different nodes.

- Orphan Boards (Medium): Board entry exists but has no proper association in the hierarchy.

## 14.4 INV-04 – MW Link-Level Parameters & Anomalies

The system must validate and audit all MW link parameters. For each parameter, the system tracks availability, new discovery, updates, removal, and non-uniform values. Key parameters include:

#### 1. Tx / Rx Frequency:

Operating transmit and receive frequencies configured on MW links. Non-uniform links are identified where A-end or B-end frequency does not align with the MIDS Frequency table for the respective circle.

#### 2. Channel Bandwidth:

Channel bandwidth (e.g., 7/14/28/56 MHz) should align with the Tx/Rx frequency slot of the link as specified in the MIDS Frequency table.

#### 3. Modulation Scheme:

Modulation level used on the MW link (e.g., QPSK, 64QAM, 256QAM). Non-uniform values are identified where modulation is inconsistent with bandwidth and capacity. The following Modulation Identification Table is used for validation:

|**Modulation**|**Modulation Order** **(M)**|**Spectral** **Efficiency** **(bps/Hz)**|
|---|---|---|
|BPSK|2|1|
|QPSK|4|2|
|8QAM|8|3|
|16QAM|16|4|
|32QAM|32|5|
|64QAM|64|6|
|128QAM|128|7|
|256QAM|256|8|
|512QAM|512|9|
|1024QAM|1024|10|

**Modulation Identification Formula:**

Spectral Efficiency = (Capacity / Channel Spacing) / K

where K = 0.85 for Ceragon and 0.80 for other vendors (except E-Band). E-Band K values are vendor-specific (Ceragon: 0.88–0.95, Nokia: 0.87–0.94, Huawei: 0.85–0.92, Aviat: 0.90).

#### 4. Capacity / Throughput:

Configured or achieved link throughput. Non-uniform values are identified where capacity is inconsistent with modulation and bandwidth.

#### 5. ATPC (Adaptive Transmit Power Control):

ATPC enable/disable status. Non-uniform values occur when ATPC is mismatched between link ends.

#### 6. Link Availability Status:

Operational state of the MW link (Up/Down/Degraded). A link is classified as Up when Node1 or Node2 Rx level Min/Max is not in the range -90 to -100; it is classified as Down when the values fall within that range.

## 14.5 INV-05 – UBR Link Parameters & Anomalies

For UBR links, the following parameters are validated:

- MCS (Modulation & Coding Scheme): Non-uniform values flagged where MCS is not feasible for the reported RSSI or capacity.

- Downlink & Uplink RSSI: Non-uniform values flagged where DL–UL RSSI difference exceeds the defined threshold (e.g., ±3 dB).

- Capacity / Throughput: Non-uniform values flagged where capacity is inconsistent with bandwidth, MCS, or interface speed.

# 15 Reporting Schema

_Reporting formats may be adjusted based on customer requirements._

## 15.1 RAN Node Report (RAN_Node_Report)

The Node Report provides detailed visibility of each RAN Node (eNodeB/gNodeB/SRAN). It ensures correct inventory tracking, parameter validation, and compliance for reporting and audits. The following schema defines the standard node-level reporting attributes:

|**Column Name**|**Description**|**Example**|
|---|---|---|
|Node_ID|Unique network element ID(MRBTS/eNBID/gNBID)|MRBTS-901305|
|Node_Name|Human-readable node name|MP1305|
|Vendor|Vendor name(Nokia/Ericsson)|Nokia|
|Technology|Highest technology present at node|SRAN|
|Latitude|Site latitude in decimal format|23.8435676|
|Longitude|Site longitude in decimal format|78.735369|
|Cabinet_Model|Node cabinet model|AMIA AirScale Indoor Subrack|
|Product_Code|Cabinet product code|473098A|
|Primary_IP|Main OAM or control plane IP|100.89.80.243|
|IP_Description|CPLANE/UPLANE/OAM classification|CPLANE|
|IP_Type|IPv4 / IPv6|IPv4|
|VLAN|VLAN ID|1105|
|Subnet_Mask|Prefix length|27|
|Gateway_IP|Default gateway for node|100.89.80.254|
|EMS_Name|EMS name/source|OSS_1|
|EMS_IP|EMS IP or CM dump source folder|10.10.10.5|

The reporting output will display complete details for all nodes within the defined scope. Each node entry will include its associated identifiers, configuration details, technology type, hardware mapping, and relevant performance or validation parameters. The output ensures a comprehensive and accurate view of every node, enabling end-to-end trace ability and verification.

Reporting Format for Enodeb node: -

Reporting Format for SRAN Nodes After Addition of BTS: -

Reporting Format for Ghost/Orphne node: -

**CIR NO SIT SITE LATI LON LOCATIO NOD EM EMS CREAT LAST CL DE NODE E SOUR TUD GITU N E S NAM ED UPDAT** **E ID NAME ID CE E DE SOURCE TYPE IP E DATE ED**

## 15.2 RAN Cell Report (RAN_Cell_Report)

### 15.2.1 4G Cell-Level Schema

The 4G Cell Report provides detailed visibility of each LTE cell under a Node, ensuring inventory accuracy, audit validation, and compliance reporting. The following schema applies:

|**Field**|**Description**|**Example Value**|
|---|---|---|
|Node ID|Parent Node identifier(MRBTS/MeContext)|MRBTS-901305|
|Node Name|Logical Node name|EBH_ME_IS_ABC|
|Site ID|Site identifier mapped to Node/Cell|MP1305_MP|
|Site ID Source|Whether Site ID derived from Node, Cell, or Both|Node/Cell/Both|
|EnodeB ID|eNodeB identifier from CM dump|LNBTS-1234|
|EnodeB Name|eNodeB name from CM dump|LNBTS-201305|
|MCC|Mobile CountryCode|404|
|MNC|Mobile Network Code|93|
|Cell Name|Cell identifier(logical name)|MP_E_F1_OM_MP1305A_A|
|Cell ID|Unique Cell IDper Node|201305-11|
|TAC|TrackingArea Code|1435|
|EARFCN UL|Uplink frequency channel number|19674|
|EARFCN DL|Downlink frequency channel number|1674|
|Bandwidth UL|Uplink bandwidth(MHz)|100|
|Bandwidth DL|Downlink bandwidth(MHz)|100|
|Cell Admin Status|Administrative status(Locked/Unlocked)|Active|
|Duplex Mode|LTE duplex mode(FDD/TDD)|FDD|
|CGI|Cell Global Identity= MCC + MNC + Node ID + Cell ID|404-93-201305-102|
|Latitude|GPS latitude of Cell|23.8435676|
|Longitude|GPS longitude of Cell|78.735369|
|RU Model|Radio Unit model|FRGT|

|RU Serial Number|Radio Unit serial number|K9155245309|
|---|---|---|
|EMS IP|EMS system IP from dump|OSS CM Dumps folder|
|EMS Name|EMS system name|OSS CM Dumps mapping sheet|
|Insert Date|First discovery timestamp|First Discovered|
|Update Date|Last update timestamp|Last Updated|

#### Reporting format for 4G cell Report: -

### 15.2.2 5G Cell-Level Schema

The 5G Cell Report provides visibility of each NR Cell (gNodeB/NRCellDU), ensuring end-to-end compliance and audit trace ability. The schema mirrors the 4G Cell Report with 5G-specific fields replacing EARFCN with NRARFCN and eNodeB ID with gNodeB ID.

### 15.2.3 2G Cell-Level Schema

The 2G Cell Report captures BTS-level cell information from Nokia BCF-class dumps. Key fields include BTS ID, BTS Name, Cell ID, LAC, RAC, BCCH ARFCN, GPRS Enabled status, Parent BSC ID/Name, CGI, MCC/MNC, and Site ID.

## 15.3 RAN Hardware Report (RAN_Hardware_Report)

The Hardware Report provides visibility of installed physical components (cabinets, boards, modules) under each Node. It ensures tracking of hardware inventory, hardware versions, and vendor-specific details. Hardware inventory is split into two sub-reports:

- Cabinet Report: Provides all physical cabinet-level hardware details associated with each node.

- • Board Report: Captures all board-level components, slot mapping, and hardware placement within each cabinet.

|**Field**|**Description**|**Example Value**|
|---|---|---|
|Node ID|Parent Node identifier(MRBTS/MeContext/NRBTS)|MRBTS-901305|
|Node Name|Logical Node name|EBH_ME_IS_ABC|
|Cabinet Name|Cabinet model/type installed|AMIA AirScale Indoor Subrack|
|Board Name|Name of the installed hardware board|FRGT|
|Board Serial No|Unique serial number of the board|K9155245309|
|Product Code|Vendor product code for the board|472810A.102|
|HW Version|Hardware version number|101|
|Vendor|OEM vendor providing the hardware|Nokia|
|EMS IP|EMS system IP from dump|OSS CM Dumps folder|
|EMS Name|EMS system name|OSS CM Dumps mapping sheet|
|Insert Date|First discovery timestamp|First Discovered|
|Update Date|Last update timestamp|Last Updated|

_After the addition of the BTS node, the reporting schema remains the same. For SRAN nodes, the Node ID remains unchanged and 2G hardware details are added. For standalone BTS nodes, the Node ID is derived in the format BSC-XXXXXX/BCF-XXX._

#### Cabinet Reporting format: -

**E SUPPORTE CI NO CABIN CABINET CABINET VE M EMS D SI CREA LAST RC DE ET PRODUCT SERIAL ND S NAM TECHNOLO TE TED UPDA** **LE ID NAME NAME NUMBER OR IP E GY ID DATE TED**

Board Reporting format: -

## 15.4 RAN IP Report (RAN_IP_Report)

The IP Report provides complete visibility of all plane-wise network address assignments under each node, covering C-Plane, U-Plane, and OAM Plane IP distributions along with mapped VLAN IDs, subnet ranges, gateway definitions, and descriptive routing attributes. This ensures accurate tracking of transport separation, signalling paths, management reachability, and end-to-end IP utilization.

After the addition of the BTS node, the IP reporting schema remains the same as the existing IP report. For SRAN nodes, the Node ID and node name remain unchanged. The IP details are updated by adding BTSMPLSNE (management/transport IP) and ABIS IP for 2G, and the supported technologies are reflected accordingly (e.g., 2G + 4G + 5G).

For standalone BTS nodes (BTS), the node name and Node ID are derived based on parsing in the format BSCXXXXXX/BCF-XXX, and the corresponding IP details (M-plane and ABIS IP) are mapped to the same node as per the available dumps and configuration data.

#### Reporting Format: -

**S CI N IP PL IP U CRE LAS R O NO AD V AN T GA B SI SUPPO NO E EM LA LO ATE T C D DE DR L E Y TE N T RTED DE M S TIT NGI D UPD L E NA ES A TY P WA E E TECHN TY S NA UD TU DAT ATE** **E ID ME S N PE E Y IP T ID OLOGY PE IP ME E DE E D**

## 15.5 RAN Core IP Report (RAN_Core_IP_Report)

The Core IP Report extends the IP reporting module to include end-to-end destination IP mapping between the RAN node and Core network interfaces. This covers User Plane (U-Plane) termination toward SGW and Control Plane (C-Plane) termination toward MME, ensuring complete routing visibility and plane-wise isolation.

In the **Remote IP** section, the IP of the destination node is mapped against the SRAN node. For BTS connectivity, the remote node name is mapped as **BSC ID** .

For standalone BTS nodes (BTS), the node name and Node ID are derived based on parsing in the format **BSCXXXXXX/BCF-XXX** , and the corresponding remote IP details are mapped against the respective **BSC IP and BSC name**

Reporting Format: -

## 15.6 MW Reports

### 15.6.1 MW Site Report

The MW Site Report consolidates sites from RAN, MW, and UBR domains into a unified view. Sites where latitude/longitude is unavailable from RAN GPS are populated from the MIDS Application MW LB Report and UBR LB reports. Key attributes include Circle, Site ID, Site Source, Domain (RAN+MW+UBR), Site Category (BTS Site / Standalone MW / Standalone UBR), Latitude, Longitude, Location Source, and EMS/NMS details.

|**Attribute**|**Sample Value**|**Logic**|
|---|---|---|
|Circle|GJ|Circle ID|
|Site ID|865393_GJ|Site ID derived from MW Node & RAN report|
|Site Source|Both|Addition for MW as if not available in Ran than either MW Node or UBR Node or MW+UBR Node|
|Domain|RAN+MW+UBR|If Site Available in RAN & MW/UBR Both than its will be RAN+MW , else if present only in RAN than RAN or if present only in MW/UBR than if will be "MW" or if only UBR than value will be UBR|

|Site Category|BTS|If SiteID having RAN+MW/UBR than its “BTS Site” , IF Site ID not Found in RAN but have MW+UBR or MW only than Standalone MW , if  Site ID having only UBR Node than Standalone UBR.|
|Latitude|21.1680654|Lattitude value w.r.t Site ID|
|Longitude|73.0091009|longitude value w.r.t Site ID|
|Location Source|GPS|if Site Already drived from RAN than take value from RAN Site Report , Location Source Value. If Site ID derived from MW /UBR & Found in MIDS than value will be MIDS else value will be  "Not Found"|
|EMS/NMS IP|10.81.82.149|if Site Source value is RAM+MW/UBR or RAN+MW or MW than value will be respective MW NMS IP if RAN+UBR or UBR onlythan UBR NMS IP else B|
|EMS/NMS Name|Bharti-India-Nokia- GUJ12||
|Insert Date|02-12-2025|First Date when Site Discover in NETIQ|
|Update Date|19-12-2025|Last Date when Site Update in NETIQ|

### 15.6.2 MW / UBR Node Report

The MW/UBR Node Report is provided as three separate views: MW Report (MW nodes only), UBR Report (UBR nodes only), and All Txn Node Report (all transmission nodes). Key node attributes include Node ID, Node Name, Node Type/Model, Manufacturer, Node IP Address, Site ID, SW/HW Version, Node Category, and EMS/NMS details.

|**Attribute**|**Sample Value**|**Logic**|
|---|---|---|
|Circle|GJ|Circle ID of Node|
|Node ID|10.12.23.40_GJ|Node ID derived from respective Vendor FRS|
|Node Name|ABCD|Node Name Discover from NMS Dump|
|Node Type|||
||IP-20C|Node Model Value as Per Dump|
|Manufacturer|Ceragon|Vendor name of Node|
|Device Mode||Onlyfor UBR|
|Node Status||Onlyfor UBR|
|Node IP Address|10.12.23.40|IP address of Node|

|Node MAC Address||Mac address asper discovered in Dump|
|Site ID|ABC_GJ|Site ID of Node|
|SW Version||SW Version as derived from Dump|
|HW Version||SW Version as derived from Dump|
|Node Category|MW|Asper derived from DUMP|
|EMS/NMS IP|10.123.23.135|NMS IP from Which Node discovered|
|EMS/NMS NAME|Ceragon Netmaster|NMS NAME from Which Node discovered|
|Insert Date|10-12-2025|DiscoveryDate when it discovered first in NETIQ|
|Update Date|10-12-2025|DiscoveryDate when it discovered last in NETIQ|

### 15.6.3 MW Hardware Report

The MW Hardware Report is organized into Cabinet Report and Board Report sub-sections. The Board Report captures vendor-specific attributes for Ceragon, Radwin, and Cambium equipment including cabinet/shelf/slot/board hierarchies, serial numbers, product numbers, and HW/SW versions.

#### 15.6.3.1 Cabinet Report:

|**Field**|**Description**|**Example Value**|
|---|---|---|
|**Node ID**|Node ID asper DumpDiscovery||
|**Node Name**|Node Name asper DUMP|EBH_ME_IS_ABC|
|**Node Type**|Node Model as per Dump|AMIA AirScale Indoor Subrack|
|**Site ID**|Site Name asper Vendor logic|FRGT|
|**Node Serial** **No**|Cabinet Serial Number as per FRS  , Only for Ceragon Ip-10G or Fiber IP-10G Shelf S.no will be consider under this.|K9155245309|
|**Product** **Code**|||
|**Node** **Category**|MW or UBR|UBR|

|**Field**|**Description**|**Example Value**|
|---|---|---|
|**HW Version**|Hardware version number.|101|
|**Vendor**|OEM vendor providing the hardware.|Nokia|
|**EMS/NMS IP**|EMS system IP from dump.|10.12.34.43|
|**EMS/NMS** **Name**|EMS system name.|OSS CM Dumps ip folder MappingSheet|
|**Insert Date**|First discovery timestamp.|First Discovered|
|**Update Date**|Last update timestamp.|Last Updated|

#### 15.6.3.2 Board Report: -

|**Report -** **Attributes**|**Ceragon-** **Attributes** **in** **Discovery**|**Radwin-Attributes in** **Discovery**|**Cambium-** **Attributes in** **Discovery**| **Sample Value**|**Logic /** **Definition**|
|---|---|---|---|---|---|
|CIRCLE|CIRCLE|Circle|Circle|GJ|Circle ID|
|NODE ID|NODE_ID|NODE_ID|Node ID|10.12.23.43_GJ|Unique system- generated or NMS node identifier.|
|Node Name|NODE_NAME|NODE_NAME|Node Name|GJ_AHM_POP01_MW| Logical node name as per approved MW/UBR nomenclature.|
|Node Type|NODE_TYPE|NODE_TYPE|Node Type|MW / UBR|Derived from vendor technology or node role.|
|Cabinet Number|CABINET INDEX|CABINET_Index|Cabinet Index| 1|If not presnet take By deafult "1"|
|CABINET NAME|CABINET NAME|CABINET_TYPE|Cabinet Type| IP-20|Physical cabinet identifier within the node.|
|CABINET SERIAL NUMBER|CABINET SERIAL NUMBER|CABINET_SERIAL_NUMBER|Cabinet Serial Number| CERA20C12345|Unique hardware serial number of cabinet.|
|CABINET PRODUCT NUMBER|CABINET PART NUMBER|CABINET_PART_NUMBER|Cabinet Part Number|||
|Shelf Number|SHELF INDEX|SHELF_INDEX|Shelf Index|1|Physical shelf index inside cabinet.|
|Shelf NAME|SHELF TYPE|SHELF_TYPE|Shelf Type|SHELF-01|Shelf logical name inside cabinet.|

|Shelf PRODUCT NAME|SHELF SERIAL NUMBER|SHELF_PART_NUMBER|Shelf Part Number|IP-20C|Shelf model as reported by EMS/NMS.|
|---|---|---|---|---|---|
|Shelf SERIAL NUMBER|SHELF PART NUMBER|SHELF_SERIAL_NUMBER| Shelf Serial Number|SHF20C67890|Unique serial number of shelf.|
|Slot Index|SLOT INDEX|SLOT_INDEX|Slot Index|3|Physical slot number within shelf.|
|Index on Slot| INDEX ON SLOT|INDEX_ON_SLOT|Index On Slot| 1|Logical position/index on slot (if multi- board supported).|
|BOARD NAME|BOARD NAME|BOARD_TYPE|Board Type|RFU-E-80|Board name as per vendor definition.|
|BOARD PRODUCT CODE|BOARD PART NUMBER|PART_NUMBER|Board Part Number|RFU-E-80-CERA|Vendor product / part code for board.|
|BOARD SERIAL NUMBER|BOARD SERIAL NUMBER|SERIAL_NUMBER|Board Serial Number|BRD12345678|Unique serial number of board (key audit attribute).|
|VENDOR|Manufacture Name|Manufacture Name|Manufacture Name|Ceragon|Vendor name derived from EMS / NMS source. For The ceragon take Ceragon by deafult|
|HW VERSION|HW VERSION|BOARD_HW_VERSION|HW Version|V7.2|Hardware / firmware version running on board. Incase Of Ceragon HW/SW not available dump So keep blank|
|SW Verson|||||SW Version|
|EMS IP|EMS IP|NMS_IP|NMS IP|10.64.90.99|IP address of EMS managing the node.|
|EMS NAME|EMS NAME|NMS_NAME|NMS NAME|CERAGON_EMS_GJ| Logical EMS/NMS system name.|

|SITE ID|SITE_ID|SITE_ID|Site ID|AHM001_GJ|Unified Site ID aligned with RAN / MW planning.|
|---|---|---|---|---|---|
|SUPPORTED TECHNOLOGY|Deafult MW|UBR|UBR|MW / UBR|Technology supported by the board.|
|Board Discovery Source|Board Discovery Source|Default NMS|Default NMS|NMS/Static|For the Additional create board take as static and for NMS discovered taken as NMS|
|CREATED DATE||||15-06-2024|First discovery date in NMS / MIDS.|
|LAST UPDATED||||10-01-2025|Last update timestamp from latest NMS dump.|

---|---|---|
|Port Index|Port No.|2||
|Port Name|Null|||
|Port Type|Port Type|SFP||
|VLAN Trunk ||||||||
|Port Speed|Port Speed (Mbps)|||
|Port administrative|Admin Status|||
|Port Status e|Operational Status |e||

### 15.6.4 MW Link Report

The MW Link Report provides a comprehensive view of all MW transmission links. Key attributes include Link ID, Link Name, Equipment models at both ends, Vendor, Site A and Site B, VLAN, IF Board details, ODU details, Link Configuration, Ethernet Capacity, Total Link Capacity, Tx/Rx Frequencies, Modulation, Channel Spacing, and performance metrics (Max/Min Tx/Rx Power over 24 hours), ATPC status, and ACM details. Below is format for MW link Report.

|**Attribute**|**Logic**|**Sample Value**|
|---|---|---|
|Circle|Circle ID|AP|
|Link ID|link Unique key|2401:4900:d0:40d4:0:182:0:542_AP-1- 1-0-0- 1_2401:4900:d0:40d4:0:182:0:543_AP- 1-1-0-0-1|
|Link Name|SiteA-Site B|HY1427-HY3213|
|Equipment 1 Model|Ne1 Model name/node type|WTM 4800|
|Equipment 2 Model|NE2 Model Name|WTM 4800|
|Vendor Name|Manufactrer Name|Aviat|
|Site 1|Site ID w.r.t NE1|HY1427|
|Site 2|Site ID w.r.t NE2|HY3213|
|NE ID 1|NE 1 ID/node id|2401:4900:d0:40d4:0:182:0:542|
|Node Name1|NE1 Node Name||
|NE ID 2|NE 2 ID|2401:4900:d0:40d4:0:182:0:543|
|Node Name 2|NE2 Node Name||
|Link Vlan|Vlan ID running over either of one or both node inteface|########|

||In the case of 2+0 XPIC, 4+0 XPIC, and MIMO, if a VLAN is available on the interface in the Port Report that is used as an aggregated interface for the link, the aggregated interface VLAN should be copied from the Port Report to the Link Report under the VLAN column. The Site 1 Node VLAN should appear before the “-”, and the Site 2 Node VLAN should appear after the “-”. [sites] Sask |20xPIc |aeoxeic|mmo aezregatetnd |oagresatelnd | yo] ve | veg Nodetintertace|Nodelinterface aggregatelink2|aggregatelink2 Y y Nodelinterface |Node2interface = ad ||
||The aggregate link node interface is created using the combination of: NodeID + CabinetIndex + ShelfIndex + SlotIndex + Indexon slot + PortIndex. This interface can be matched with the Port Report by segregating and mapping these parameters accordingly.      aegregstelint® | aggregateLinn® Nodelinterface |Node3interface ve Yes/No||
|IF Board 1|link Board name of NE1|mmwRFModule|
|IF Board 2|link Board name of NE2|mmwRFModule|
|ODU 1|ODU Board name for NE1|RFU-C|
|ODU 2|ODU Board name for NE2|RFU-C|
|Link Configuration|Link Configuration value|1+0 (SA-Eband)|
|Ethernet Capacity||182.679|
|(Mbps)|||
|Max E1 capacity|||
|FreqChannelTx||71500|
|Modulation||qam-64|
|FreqChannelRx||81500|
|Total Link Capacity (Mbps)||1125.523|
|Channel Spacing||250|
|Highest Modulation Node 1||qam-64|
|Highest Modulation Node 2||qam-64|

|NE1 Cabinet Index|||
|NE1 Shelf Index|||
|NE1 Slot||0|
|NE1 Port||1|
|NE2 Cabinet Index||1|
|NE2 Shelf index||1|
|NE2 Slot||0|
|NE2 Port||1|
|Bandwidth||1125.523|
|Lowest-Order AM for Node 1||qpsk|
|Lowest-Order AM for Node 2||qpsk|
|Node1 Max Tx Power(24- Hour)|Node1 Max Tx Power(24-Hour) From NMS parsing||
|Node2 Max Tx Power(24- Hour)|Node1 Max Tx Power(24-Hour) From NMS parsing report||
|Node1 Min Tx Power(24- Hour)|From NMS parsing report||
|Node2 Min Tx Power(24- Hour)|From NMS parsing report||
|Node1 Max Rx Level(24- Hour)|From NMS parsing report||
|Node2 Max Rx Level(24- Hour)|From NMS parsing report||
|Node1 Min Rx Level(24- Hour)|From NMS parsing report||
|Node2 Min Rx Level(24- Hour)|From NMS parsing report||
|Node1 ATPC Status|From NMS parsing report||
|Node2 ATPC Status|From NMS parsing report||
|Node1 Max ACM|From NMS parsing report||

|Node2 Max ACM|From NMS parsing report||
|Node1 Min ACM|From NMS parsing report||
|Node2 Min ACM|From NMS parsing report||
|Aggregate node 1 for site A|From NMS parsing report||
|Aggregate node 2 for site B|From NMS parsing report||
|D-XPIC TX Frequency|From NMS parsing report||
|D-XPIC RX Frequency|From NMS parsing report||
|EMS1/NMS IP1|From NMS parsing report||
|ENM1/NMS1 NAME|From NMS parsing report||
|EMS2/NMS IP2|From NMS parsing report||
|EMS2/NMS2 Name|From NMS parsing report||
|Link NMS1 Name|From NMS parsing report||
|Link NMS1 Name|From NMS parsing report||
|FreqBand|Site A Tx Freq [MHz] & Site Z Tx Freq [MHz]|23|
|Aggergation Link ID|The Aggregation Link ID create with the combination of following attributes: LinkName_Manufacture_FreqBand  if unique value will be different than Value will be seaperated by","|1005_MU- 2064_MU_Ceragon_23,1005_MU- 2064_MU_Ceragon_15|

|Aggregation Link Detail |Rest links LinkID that are agreegated in each vendor for unique link Configuration |**10.64.119.101_MU-1-1-1-0-1** **10.64.119.100_MU-1-1-1-0-1,** **10.64.119.102_MU-1-1-0-0-1** **10.64.119.99_MU-1-1-0-0-1,** **10.64.119.102_MU-1-1-1-0-1** **10.64.119.99_MU-1-1-1-0-1,** |
|Insert Date |||
|Update Date |||
### 15.6.5 UBR Link Report

The UBR Link Report captures unlicensed band radio link parameters with Cambium and Radwin vendor-specific attribute mappings. Key fields include Link ID, Node details for both endpoints, Frequency, Channel Spacing, UL/DL Modulation, Link Configuration, Capacity, RSSI values, and VLAN information.

Below is Format for UBR link Report

|**Main Report Attribute**|**Cambium Report Attribute**|**Radwin attribute**|
|---|---|---|
|Circle|CIRCLE|CIRCLE|
|Transmission Link ID|LINK_ID|LINK_ID|
|LINK_NAME|LINK_NAME|LINK_NAME|
|Node1_ID|NODE1_ID|NODE1_ID|
|Node1_Name|NODE1_NAME|NODE1_NAME|
|Site1|SITE1|SITE1_ID|
|Node1_Type|NODE1_TYPE|NODE1_TYPE|
|NODE1_DEVICE_MODE|w.r.t Node ID node name from node report|w.r.t Node ID node name from node report|
|NODE1_CABINET_INDEX|NODE1_CABINET_INDEX|NODE1_CABINET_INDEX|
|NODE1_SHELF_INDEX|NODE1_SHELF_INDEX|NODE1_SHELF_INDEX|
|NODE1_SLOT_INDEX|NODE1_SLOT_INDEX|NODE1_SLOT_INDEX|
|NODE1_INDEX_ON_SLOT|NODE1_INDEX_ON_SLOT|NODE1_INDEX_ON_SLOT|
|NODE1_PORT_INDEX|NODE1_PORT_INDEX|NODE1_PORT_INDEX|
|NODE2_ID|NODE2_ID|NODE2_ID|
|NODE2_DEVICE_MODE|w.r.t Node ID node name from node report|w.r.t Node ID node name from node report|
|NODE2_NAME|NODE2_NAME|NODE2_NAME|
|SITE2_ID|SITE2|SITE2_ID|
|NODE2_TYPE|NODE2_TYPE|NODE2_TYPE|
|NODE2_CABINET_INDEX|NODE2_CABINET_INDEX|NODE2_CABINET_INDEX|
|NODE2_SHELF_INDEX|NODE2_SHELF_INDEX|NODE2_SHELF_INDEX|
|NODE2_SLOT_INDEX|NODE2_SLOT_INDEX|NODE2_SLOT_INDEX|
|NODE2_INDEX_ON_SLOT|NODE2_INDEX_ON_SLOT|NODE2_INDEX_ON_SLOT|
|NODE2_PORT_INDEX|NODE2_PORT_INDEX|NODE2_PORT_INDEX|
|NODE_CATEGORY|NODE_CATEGORY|UBR (By deafault)|
|FREQUENCY_TX|FREQUENCY_TX|FREQUENCY_TX|
|FREQUENCY_TX2|FREQUENCY_TX2|#N/A|
|FREQBAND|FREQBAND|FREQUENCY_BAND|
|CHANNEL_SPACING|CHANNEL_SPACING|CHANNEL_SPACING|
|CHANNEL_SPACING2|CHANNEL_SPACING2|#N/A|
|UL_MODULATION|UL_MODULATION_MHZ|UL_MODULATION(MHz)|
|UL_MODULATION_2|UL_MODULATION_2_MHZ|#N/A|
|DL_MODULATION|DL_MODULATION_MHZ|DL_MODULATION(MHz)|

---|---|
|DL_MODULATION_2|DL_MODULATION_2_MHZ|Extra column|
|AGGREGATION_LINK_ID|AGGREGATION_LINK_ID|Crete as per below LInk name_manufacturure_freqBand|
|LINK_CONFIGURATION|LINK_CONFIGURATION|LINK_CONFIGURATION|
|NMS_IP|NMS_IP|mismatch|
|NMS_NAME|NMS_NAME|mismatch|
|ODU1|ODU1|ODU1|
|ODU2|ODU2|ODU2|
|NODE2_BOARD|NODE2_BOARD|NODE2_BOARD|
|NODE1_BOARD|NODE1_BOARD|NODE1_BOARD|
|LINK_TYPE|LINK_TYPE|LINK_TYPE|
|ETHERNET_CAPACITY|ETHERNET_CAPACITY|ETHERNET_CAPACITY|
|TOTAL_LINK_CAPACITY|TOTAL_LINK_CAPACITY|TOTAL_LINK_CAPACITY|
|ANTENNA_GAIN|ANTENNA_GAIN|ANTENNA_GAIN|
|TX_POWER(dBm)|TX_POWER_DBM|TX_POWER(dBm)|
|TX_POWER_2_DBM|TX_POWER_2_DBM|#N/A|
|CAPACITY_LICENSE|CAPACITY_LICENSE|#N/A|
|UL_RSS(dBm)|UL_RSS_DBM|UL_RSS(dBm)|
|UL_RSS_2_DBM|UL_RSS_2_DBM|#N/A|
|DL_RSS(dBm)|DL_RSS_DBM|DL_RSS(dBm)|
|VLAN1|VLAN1|VLAN1|
|VLAN2|VLAN2|VLAN2|
|NMS_IP1|NMS IP of NE1 Node|NMS IP of NE1 Node|
|NMS_NAME1|NMS_NAME of NE1 Node|NMS_NAME of NE1 Node|
|NMS_IP2|NMS IP of NE2 Node|NMS IP of NE2 Node|
|NMS_NAME2|NMS_NAME of NE2 Node|NMS_NAME of NE2 Node|
|Link NMS IP|Cambium NMS IP where Link Present|Radwin NMS IP where Link Present|
|Link NMS Name|Cambium NMS IP where Link Present|Radwin NMS Name where Link Present|

### 15.6.6 IP/VLAN Report:

#### 15.6.6.1 Vlan Report

Below will be Vlan Report format.

|**Node ID**|**10.186.37.155_UBR_CN**|**System-generated unique Node ID** **created using Node IP + Domain** **(MW/UBR) + Zone/Circle after** **normalization.**|
|---|---|---|
|**Node Name**|CHUBRLAKE3|Fetched directly from**NMS node name**|

|**Site ID**|LAKE3_CN|Derived from node Name attribute and normalized using**site matching & naming** **rules**.|
|---|---|---|
|**Description**|UBR Access Port|Populated from**interface description**field in NMS; left blank if not available.|
|**Domain**|MW|MW or UBR will be Input as per technology FRS parsing  logic.|
|**Node Type**||Take from Node Report w.r.t Node ID & Node NAme|
|**Cabinet**|1|Defaulted to**1**when cabinet hierarchy is not explicitly maintained in NMS.|
|**Shelf**|1|Value will be as per Interface Shelf slot value|
|**Slot**|7|Parsed from**interface name pattern**(e.g., slot/port or 7/1) using vendor-specific rules.|
|**Index on Slot**|0|Slot index value as per DUMP discovery|
|**Port**|1|Port index value asper logic mention in FRS|
|**VLAN Trunk**|C-VLAN|Vlan Trunk value asper NMS discover logic|
|**Manufacturer**||VLAN report related Manufacturer name|
|**EMS/NMS IP**|10.10.20.5|Fetched from**EMS/NMS system** **configuration**associated with the node discovery source.|
|**EMS/NMS Name**|Cambium-EMS-CN|Populated from**EMS/NMS identifier**from which the dump was collected.|
|**Insert Date**|16-10-2025|Auto-captured system date when interface is **first discovered**from NMS dump.|
|**Update Date**|22-12-2025|Auto-updated system date when interface record is**refreshed or modified**via latest dump.|

#### 15.6.6.2 IP Report

Below will be IP Report format.

|**Attribute Name**|**Sample Value**|**Logic (Derived from Dump** **Discovery)**|
|---|---|---|
|**CIRCLE**|GJ|Derived from**site-to-circle** **mapping**using Site Master or EMS regional mapping.|
|**NODE ID**|10.23.14.72_GJ|Fetched from**EMS node unique** **identifier**; used as primary node reference.|

|**NODE NAME**|GJMWNMSAB1kk|Derived from**EMS node name** and validated against accepted node nomenclature rules.|
|---|---|---|
|**IP ADDRESS**|2401:4900:8c:2454:0:e7c:0:21e|Primary IP address assigned to MW-connected node interface, fetched from**IP inventory dump**.|
|**VLAN**|1623|Derived from**interface VLAN** **configuration**mapped to the MW backhaul interface.|
|**PLANE TYPE**|||
|**IP TYPE**|IP_V6|Derived based on**IP address** **format**(IPv6 or IPv4).|
|**GATEWAY IP**|2401:4900:8c:2454:0:e7c:0:201|Default gateway associated with the IP subnet, fetched from **routing/IP pool configuration**.|
|**SUBNET**|120|Derived from**CIDR prefix length** of the assigned IP address.|
|**SITE ID**|GT2160_GJ|Derived from**site master** **mapping**linked to the node location.|
|**SUPPORTED** **TECHNOLOGY**|4G/5G|Derived from**node capability /** **RAT support**fetched from EMS configuration.|
|**NODE TYPE**|SRANBS|Derived from**node function / role** classification in EMS (e.g., SRAN, MRBTS).|
|**Manufacturer**||IP assigned manufacturer Name|
|**EMS IP**|10.81.82.149|IP address of the**EMS/NMS** **system**from which the IP data dump is collected.|
|**EMS NAME**|Bharti-India-Nokia-GUJ12|Logical name of EMS/NMS source system, derived from**EMS** **metadata**.|
|**LATITUDE**|23.1242446|Fetched from**site geolocation** **data**available in EMS or Site Master.|

---|---|
|**LONGITUDE**|72.0542164|Fetched from**site geolocation** **data**available in EMS or Site Master.|
|**CREATED DATE**|02-12-2025 19:15|System captured timestamp when IP record is**first discovered** in EMS/NMS dump.|
|**LAST UPDATED**|19-12-2025 11:43|System captured timestamp when IP record is**last refreshed** **or modified**.|

### 15.6.7 Planned vs Configured MW/UBR Link Report

This report compares planned MW/UBR links in MIDS against configured links available in the NMS dump. The base dataset is the MIDS MW LB report, considering only links with AT Accepted, Soft AT Accepted, or TS Completed & Upgrade Completed status in MIDS. The report validates whether all planned and accepted MW/UBR links are correctly configured and visible in the NMS dump for the corresponding Site IDs.

Link matching between MIDS and NMS is performed using composite keys:

- MIDS: HOP ID + Manufacturer.

- NMS: Link ID (Site A–Site B or Site B–Site A) + Manufacturer.

The report highlights the count of planned links that are: Present in NMS, Missing in NMS, or Mismatched (partial or incorrect configuration). Separate views are generated for MW links and UBR links.

## 15.7 Sample Inventory Report (Live Tool)

The schema defined in this section is surfaced to users as interactive report grids. The example below shows the RAN node inventory as rendered in the platform, with the toolbar (views, columns, filters, export) and footer (record count, last-refreshed).

_Figure: RAN Node inventory report — schema rendered as an interactive grid (live tool)._

## 15.8 Report Generation — Implementation Note

Reports are not built manually; each grid is generated from the latest normalised inventory for the active filter context. Column definitions follow the schema in this section, and the last-refreshed indicator reflects the most recent completed cycle.

## 15.9 Service Stitching Output Report (E2E_Stitching_Report)

The E2E Service Stitching Report publishes the stitched path of every RAN IP service, hop by hop from the RAN node to the Core, in the horizontal A-End / Z-End format. It is produced after every stitching pass from the logic in §9.10 and is accompanied by the AI Audit Report for Partial and Unresolved services.

### 15.9.1 Report Structure

- **One row per hop per service:** each service (composite key RAN_Node_ID : Technology : Plane : IP) produces a sequence of rows (SEQ NO 1…n) from RAN to Core.

- **Service attributes** repeat on every row of the service; **hop attributes** describe the A-End, the link and the Z-End of that hop.

- **Result attributes** (status, score, flag) are calculated for the service and repeated on each of its rows.

- **Port Type** is not a separate column (removed 28-09-2026); it is embedded in INTERFACE and LINK ID values.

### 15.9.2 Attribute Schema

|**Group** **Service**|**Attribute** SERVICE ID|**Logic / Source** Service identifier generated by the stitching engine for the RAN IP service|**Sample Value** S1-MME_MRBTS- 803158_MH_ZQ_T_KTH3158_ MHESPUSN01_S1- MME_VLAN3713_BestEffort|
|---|---|---|---|
|**Service**|SITE ID|RAN site of the service(RAN IP Report)|KTH3158_MH|
|**Service**|4G / 5G|Technology derived from NODETYPE|4G|
|**Service**|PLANE(UP / CP / MP)|Plane classification(Step1)|UP|
|**Service**|IP ADDRESS|Service IP (RAN IP Report)|10.120.214.108|
|**Service**|GATEWAY IP|Plane-specificgatewayIP(RAN IP Report)|10.120.214.110|
|**Service**|VLAN|Service VLAN (RAN IP Report)|3713|
|**Service**|IP (CORE)|DESTINATION NODE IP from the Core IP Report(Step5)|10.1.28.201|
|**Hop**|SEQ NO|Hop sequence from RAN towards Core|1 … n|
|||Segment type — Internal (RAN→MW), MW ||
|**Hop**|TYPE|radio link (hop n), Internal (MW→L2), L2 circuit (L2→Aggregator), L3 circuit (Aggregator→Core)|Internal (RAN→MW)|
|**A-End**|SITE ID|A-End site of the hop|KTH3158_MH|
|**A-End**|LATITUDE / LONGITUDE|From the Site Report (or default sheet; never defaulted for Core sites)|20.634727 / 75.192425|
|**A-End**|DOMAIN|RAN / MW / UBR / FTTH / L2 / L3 / CORE|RAN|
|**A-End**|NODE ID / NODE NAME|Node identity of the A-End|MRBTS-803158 / MH_ZQ_T_KTH3158|
|**A-End**|INTERFACE|Port / interface per the TXN Link ID rules (port type embedded)|GETH 11/5|
|**A-End**|VLAN|Service VLAN carried on the A-End|3713|
||||MRBTS-|
|**Link**|LINK ID|TXN Link ID per the internal / external link rules|803158_MH_ZQ_T_KTH3158 GETH 11/5 - KTH3158 GETH 2/5|
|**Z-End**|SITE ID, LATITUDE, LONGITUDE, DOMAIN, NODE ID, NODE NAME, INTERFACE,VLAN|Same definitions as the A-End, for the Z-End node|KTH3158_MH · MW · 10.64.3.15_MH · KTH3158 · GETH 2/5 · 3713|
|**Circuit**|CIRCUIT LABEL (L2)|L2 Circuit from the Wireline IP_VLAN Report (Circuit Label L2 logic)|BCLJ- T144587_4G_HVPLS_PNCR01|
|**Circuit**|CIRCUIT LABEL (L3)|L3 Circuit ID (primary) / L2 Circuit (special case & fallback)|BCLJ-ML3-11-502|
|**POP**|SITE ID (L2)|Access POP site; Default_AP where applicable|PNCR01_GJ|

|**Group**|**Attribute**|**Logic / Source**|**Sample Value**|
|**POP**|SITE ID(L3)|AGW site;Default_AGW where applicable|HBIK11_GJ|
|**Result**|STATUS|Stitched / Partial / Suggested / Unresolved / Unstitched|Stitched|
|**Result**|SCORE|Composite confidence score 0–100|95|
|**Result**|FLAG|TX_SUGGESTION_FLAG (Y / N)|N|
|**Result**|REMARKS / AUDIT FLAG|AI audit remarks and flags (e.g. "Link Created as per Planning; Inventory Mismatch", MISSING_AGW)|—|

### 15.9.3 Sample Service Path

Sample service S1-MME_MRBTS-803158 (4G, UP, IP 10.120.214.108, GW 10.120.214.110, VLAN 3713, Core IP 10.1.28.201). Every row carries CIRCUIT LABEL (L2) BCLJ-T144587_4G_HVPLS_PNCR01, CIRCUIT LABEL (L3) BCLJ-ML3-11-502, SITE ID (L2) PNCR01_GJ, SITE ID (L3) HBIK11_GJ, STATUS Stitched, SCORE 95 and FLAG N. A-End and Z-End are shown as Site · Domain · Node name · Interface.

|**Seq**|**Type**|**A-End**|**Link ID**|**Z-End**|
|---|---|---|---|---|
|**1**|Internal (RAN→MW)|KTH3158_MH · RAN · MH_ZQ_T_KTH3158 · GETH 11/5|MRBTS- 803158_MH_ZQ_T_KTH315 8 GETH 11/5 - KTH3158 GETH 2/5|KTH3158_MH · MW · KTH3158 · GETH 2/5|
|**2**|MW radio link (hop1)|ABD003_GJ · MW · KTH3158 · IF 1/1|KTH3158_MH-MG1413_MH- Ceragon_Ethernet|MID001_GJ · MW · MG1413-1 · IF 1/1|
|**3**|MW radio link (hop 2)|MID001_GJ · MW · MG1413-1 · GETH 2/4|MG1413-1 GETH 2/4 - MG1413-3 GETH 2/4|HOP003_GJ · MW · MG1413-3 · GETH 2/4|
|**4**|MW radio link (hop3 → POP)|HOP003_GJ · MW · MG1413-3 · IF 0/1|MA1634_MH-MG1413_MH- Ceragon_Ethernet|PNCR01_GJ · MW · MA1634-4 · IF 0/1|
|**5**|Internal (MW → L2)|PNCR01_GJ · MW · MA1634-4 · GETH 2/4|MA1634-4_GETH 2/4_WireLine Cloud|PNCR01_GJ · L2 · CEN_Router_PNCR01 · GigabitEthernet0/1|
|**6**|Internal (L2 → L2)|PNCR01_GJ · L2 · Nokia_IDU_PNCR01|INT-PNCR01-MW-L2|PNCR01_GJ · L2 · CEN_Router_PNCR01 · GigabitEthernet0/1|
|**7**|L2 circuit (L2 → Aggregator)|PNCR01_GJ · L2 · CEN_Router_PNCR01 · GigabitEthernet0/2|BCLJ- T144587_4G_HVPLS_PNCR 01|HBIK11_GJ · L3 · Aggregator_Router_HBIK11 · Port-3/1|
||L3 circuit|HBIK11_GJ · L3 ·||SGW_GJ · CORE ·|
|**8**|(Aggregator → Core)| Aggregator_Router_HBIK11 · Port-3/2|BCLJ-ML3-11-502| SGW_Node_12 · S1-U-Port- 1|

### 15.9.4 Stitching Status & Audit Flags

|**Status**|**Score Range**|**Meaning**|
|---|---|---|
|**STITCHED**|≥ 80|All major segments resolved from NMS data with confirmed evidence|
|**PARTIAL**|70 – 79|Some segments resolved;at least one gap filled bycloud or suggestion|
|**SUGGESTED**|30 – 69|AI-inferred path; TX_SUGGESTION_FLAG = Y; field confirmation required|
|**UNRESOLVED**|< 30|Path cannot be traced beyond the last confirmed segment|
|**UNSTITCHED**|—|No link identified even with the 10 km geo-mapping rule|

|**Audit Flag**|**Raised When**|**Raised By**|
|---|---|---|
|**VLAN_MISMATCH**|Best VLAN probability match below threshold (default 70%)|Step 2 — MW identification|
|**NO_TX_NODE**|No MW / UBR / FTTH at the RAN site and no qualifying MW within 100 m|Step 2 — proximity search|
|**MISSING_TX_HOP**|RAN VLAN disappears on an intermediate MW hop|Step 3 — MW hop chain|
|**MISSING_AGW**|Gateway IP not found under WAN IP; Default_AGW assigned|Step 4 — AGW discovery|
|**SUSPECT_NON_LIVE_SER** **VICE**|Another IP / IP version of the same service is live on an AGW, this one is not|Step 4 — Case D|
|**MISSING_CORE**|DESTINATION NODE IP not found in the Core IP Report|Step5 — Core association|
|**FREE_INVENTORY_FOUND**|MW port with IF frequency but no MW Link Report entry|AI Audit — free inventory|
|**TX_SUGGESTION_FLAG =** **Y**|Link is AI-suggested (proximity, planning, geo or inferred)|Output|

### 15.9.5 AI Audit Report

Published with the stitching report for every Partial / Unresolved service processed by the AI Audit Engine.

|**Attribute**|**Content**|
|---|---|
|**SITE ID / SERVICE KEY**|RAN site and composite service key of the Partial / Unresolved record|
|**GAP TYPE**|MISSING RAN→TX, MISSING TX HOP, NO L2, L2→AGW MISSING, AGW L3→CORE ABSENT,VLAN MISMATCH|
|**CONDITION APPLIED**|CoLoco_AP / CoLoco_AGW, Condition 1, 2, 3 or 4|
|**EVIDENCE**|Reports and records used(Port Report KeyID, planning link,free inventory, geo distance)|
|**SUGGESTED LINK**|A-End, Z-End and TXN Link ID of the proposed link; Infered_MW / Default_AP / Default_AGW where created|
|**DISTANCE / PRIORITY**|Haver sine distance and the 6 km / 10 kmpriorityband(geo cases)|
|**CONFIDENCE**|Suggestion score (e.g. 75–85 free inventory + planning; 40–55 free inventory only; 30 cloud)|
|**REMARK**|Standard remark text, e.g. "Link Identified but Frequency Not Matched", "Link Created as per GEO Location Mappingusing6KM radius"|
|**STATUS**|Suggested / Partial / Unresolved / Unstitched, and resolution status of the flag|

# 16 RAN Audit Report

The following audit report formats define the standard output structure for each validation category. Formats may be adjusted based on customer requirements.

## 16.1 Node / Class / Attribute Validation Report

This report validates the completeness and correctness of node definitions, associated network classes, and mandatory attributes. Any missing node entry, undefined class, or incomplete attribute mapping is flagged for corrective action. Reporting columns: CIRCLE, ENTITY ID, ENTITY NAME, REPORT NAME, Site ID, MISSING CLASS, MISSING ATTRIBUTE, EMS IP, EMS NAME, CREATED DATE, LAST UPDATED.

#### Reporting Format: -

## 16.2 Duplicate Data Report

The Duplicate Data Audit Report is divided into focused sub-categories, each isolating duplication issues specific to node identity, radio cells, IP allocation, or hardware components:

- Duplicate Node Report: Detects repeated node entries based on same Node ID or Node Name.

- Duplicate 2G Cell Report: Captures 2G cell duplication by validating Cell ID and Cell Name.

- Duplicate 4G Cell Report: Captures LTE cell-level duplication by validating Cell ID and Cell Name.

- Duplicate 5G Cell Report: Highlights NR/5G cell duplication by checking NR Cell ID and NR Cell Name.

- Duplicate IP Report: Detects repeated or reused IP addresses across nodes and network planes (CPlane, U-Plane, OAM).

- Duplicate Hardware Report: Identifies duplicate physical inventory entries covering board serial numbers and RRU/Radio Unit serial entries.

#### Duplicate 2G Cell Report

Captures 2G cell-level duplication by validating:

- **Cell ID**

- **Cell Name**

This ensures 2G cell identifiers remain unique per site and do not overlap across reporting outputs.

#### Duplicate 4G Cell Report

Captures LTE cell-level duplication by validating:

- **Cell ID**

- **Cell Name**

This ensures 4G cell identifiers remain unique per site and do not overlap across reporting outputs.

Reporting Format: -

#### Duplicate 5G Cell Report

|• **NR**|**Cell ID**|
|---|---|
|• **NR**|**Cell Name**|

This prevents confusion in 5G cell mapping and avoids multiple registrations of the same NR cell.

|Repo|rting|Format: -|||||||||||||
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
|**CI**||**NOD**|**NOD**|||**CEL**|**ADMI**||||**E**|**EM**|**INSE**||
|**R**|**NO**|**E**|**E**|**SI**|**CE**|**L**|**N**|**ATT**|**DUPLI**|**DUPLI**|**M**|**S**|**RT**|**LAST**|
|**CL**|**DE**|**NAM**|**TYP**|**TE**|**LL**|**NA**|**STAT**|**RIB**|**CATE**|**CATE**|**S**|**NA**|**DAT**|**UPDA**|
|**E**|**ID**|**E**|**E**|**ID**|**ID**|**ME**|**US**|**UTE**|**VALUE**|**COUNT**|**IP**|**ME**|**E**|**TED**|

#### Duplicate IP Report

Detects any repeated or reused IP addresses across nodes and network planes, including:

- **C-Plane**

- **U-Plane**

- **OAM**

This prevents IP conflicts, routing failures, and management access duplication.

#### Duplicate Hardware Report

Identifies duplicate physical inventory entries, covering:

- **Board serial numbers**

- **RRU / Radio Unit serial entries**

This ensures accurate hardware-to-node mapping and prevents misrepresented or falsely duplicated equipment logs.

Reporting Format: -

## 16.3 Missing Class / Attribute Report

This report identifies incomplete configuration records in which required network classes or parameters are absent, improperly defined, or not mapped correctly within the RAN node or dumps. The report ensures configuration integrity by highlighting nodes or cells where mandatory definitions are missing.

Reporting Format: -

**Sit**

**LAST**

#### CIR ENTI ENTITY REPOR e MISSING MISSING EM EMS CREATE UPDATE CLE TY ID NAME T NAME ID CLASS ATTRIBUTE S IP NAME D DATE D

## 16.4 Nomenclature Validation Report

In this audit, the Site ID is validated against node-level and cell-level definitions to ensure every cell under the same node carries the correct and consistent Site ID. Any deviation from the standardized Site ID format — including those auto-generated through AI inference — is identified and highlighted for corrective validation.

Reporting Format: -

|**CI** **RC** **LE**|**Cell** **Na** **me**|**Obj** **ect** **ID**|**C** **I** **D** **ENode** **B** **Object** **ID**|**ENod** **eB** **Name**|**Admi** **n** **Statu** **s**|**Nod** **e** **Typ** **e**|**Curre** **nt** **Site** **ID**|**Expec** **ted** **Site ID**|**E** **M** **S** **IP**|**EMS** **NA** **ME**|**INSE** **RT** **DAT** **E**|**LAST** **UPDA** **TED**|**Re** **ma** **rks**|
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

## 16.5 Hardware & Cabinet Validation Report

This report audits whether each node contains complete cabinet and hardware information, including cabinet availability, board mapping, and verification of missing or incomplete board attributes such as product code, version, serial number, and vendor details.

## 16.6 Site ID Validation Report

This report validates that the Site ID generated from cell-level and node-level datasets is identical. Any mismatch detected between the Site ID defined at the cell layer and the Site ID associated with the node is displayed in the site audit report for corrective action.

**Reporting Format: -** **CI NOD NOD NO CEL CEL SUPPORT LA E EM INSE R NO E E DE L L ED ST TIT LON M S RT LAST CL DE NAM SITE TYP NA SITE TECHNOL AT UD GIT S NA DAT UPDA** **E ID E ID E ME ID OGY US E UDE IP ME E TED**

## 16.7 GPS Validation Report

In this audit, GPS coordinate values of both node and cell are verified for accuracy and correct mapping to the corresponding Site ID. Any mismatch or incorrect latitude–longitude alignment against the Site ID is flagged in the GPS audit report.

## 16.8 Cell-to-RU Mapping Report

This report validates that each configured cell is correctly mapped to its associated Radio Unit (RU). The audit ensures alignment between cell identifiers, RU serial details, and hardware placement. Any missing, incorrect, or unmapped Cell-to-RU association is highlighted.

Reporting Format: -

## 16.9 SRAN and 2G BTS Compliance Report

This report validates SRAN and Standalone BTS node classification using the following rules:

**Rule 1 – Check GNBCF against BCF**

From class="GNBCF", pick the BSC ID, BCF ID, and MRBTS ID. Now check if the same BSC ID, BCF ID, and SBTS ID (MRBTS) exist in class="BCF". If all three values matches — the node is SRAN.

**Rule 2 – Check BCF against GNBCF**

From class="BCF", pick the BSC ID, BCF ID, and SRAN ID. Now check if these same values exist in class="GNBCF". If they match — the node is SRAN.

#### Rule 3 – No Match Found

If the IDs(BSC or BCF or SRAN(MRBTS) id from class="GNBCF" do not match with class="BCF", or the IDs from class="BCF" do not match with class="GNBCF" — then the node is treated as a Standalone BTS.

**If rule 1 and rule 2 does not satisfied, then consider as a standalone.**

- **SRAN to BTS mapping (class = "GNBCF" ↔ class = "BCF") should be validated across all EMS IPs within the same circle.**

   - **Do not restrict mapping to a single EMS IP.**

   - **Always consider all available EMS sources within the circle for validation.**

- **If mapping is found across different OSS IPs, it should be treated as SRAN.**

   - **Report such cases in the compliance report as per defined remarks.**

   - **Consider the EMS IP where GNBCF is defined as the reference EMS IP for reporting.**

- **Any mismatch of BTS ID and MRBTS ID from both classes (GNBCF and BCF) should be captured in the compliance report in the BTS ID, BTS NAME, NODE ID and NODE NAME Column respectively.**

   - **Populate the Compliance Status and Remarks columns accordingly for both BTS and MRBTS.**

|**#Mapping **|**Compliance Status**|**Remarks**|
|---|---|---|
|Class="GNBCF" to class"|MRBTS ID NOT MATCHED WITH class="BCF"|MRBTS-XXXXX not found in class="BCF"|
|Class="GNBCF" to class"|BTS ID NOT MATCHED WITH class="BCF"|BSC-XXXXXX/BCF-XXX not found in class="BCF"|
|Class="BCF" to Class="GNBCF"|BTS ID NOT MATCHED WITH class="GNBCF"|BSC-XXXXXX/BCF-XXX not found in class="GNBCF"|
|Class="BCF" to Class="GNBCF"|MRBTS ID NOT MATCHED WITH class="GNBCF|MRBTS-XXXXX not found in class="GNBCF"|
||MRBTS ID MAPED WITH BTS ID IN Different OSS IP|BTS EMS IP: 10.10.10.10 , MRBTS EMS IP: 10.10.10.10|
||One MRBTS mapped with multiple BTS IDs|MRBTS-XXXX mapped to multiple BCF IDs: BSC- XXXXXX/BCF-XXX,BSC-YYYYYY/BCF-YYY|

## 16.10 IP Data Report

This report captures cases where extra IPs are mapped to a node, IPs are missing VLAN, gateway, subnet mask or name, and VLAN entries are missing corresponding IP details. The report ensures complete IP-to-VLAN accuracy per node.

#### Reporting Format: -

## 16.11 Audit Rule Catalogue & Implementation (RAN)

The RAN audit reports above are produced by the rule families below. Each rule runs every cycle and writes findings with a severity and the offending-element context.

|**Audit report**|**Family**|**Implementation logic(summary)**|**Severity**|
|---|---|---|---|
|**Missing Class / Attribute**|Validation|Flag elements missing a mandatory class or attribute.|High / Medium|
|**GPS Validation**|Validation|Flagmissingor out-of-range coordinates.|High|
|**Hardware & Cabinet** **Validation**|Validation|Flag incomplete or inconsistent hardware records.|Medium|
|**Site ID Validation**|Validation|Flag elements that did not resolve to a site.|High|
|**IP Data Validation**|Validation|Flag missing / malformed IP across 2G / 4G / 5G planes.|Medium|

---|---|---|
|**Audit report**|**Family**|**Implementation logic(summary)**|**Severity**|
|**Duplicate Data**|Duplicate|Flag duplicate nodes, cells, serials and IPs on natural keys.|High|
|**Cell-to-RU Mapping**|Mapping|Verify each cell maps to its serving radio unit.|Medium|
|**SRAN / 2G-BTS** **Compliance**|Mapping|Verify combined-technology nodes map per design.|Medium|

_Figure: RAN Audit — Missing Attributes validation findings (live tool)._

# 17 MW Audit Reports

The MW Audit Reports provide domain-wise visibility into inventory accuracy across MW and UBR domains, including:

- Site Report View: Consolidated sites from RAN where MW/UBR are present, and standalone MW/UBR sites with latitude/longitude fetched from MIDS/UBR LB reports.

- Node Validation Report: Domain-wise (MW & UBR) visibility of inventory accuracy.

- Duplicate Data Report: Focused duplication detection for MW/UBR node identity.

- Nomenclature Validation Report: MW/UBR node compliance with vendor and circle-specific naming conventions.

- Hardware Validation Report: Validation of board inventory completeness and accuracy.

- MW/UBR Links Validation Report: Validation of link parameters, configuration, and connectivity.

## 17.1 Site Report View:

This Report will be Consolidate Sites From RAN Site where MW /UBR present & Standalone MW /UBR Sites whom latitude & longitude value will be fetched from MIDS/UBR LB report.

|**Attribute**|**Sample Value**|**Logic**|
|---|---|---|
|Circle|GJ|Circle ID|
|Site ID|865393_GJ|Site ID derived from MW Node & RAN report|
|Site Source|Both|Addition for MW as if not available in Ran than either MW Node or UBR Node or MW+UBR Node|

---|---|

---|

## 17.2 Node Validation Report

This unified Node Audit Report provides domain-wise (MW & UBR) visibility into inventory accuracy,

## 17.3 Duplicate Data Report:

#### Duplicate Data Audit Reporting Overview

For accurate detection and correction of duplicated records, the audit reporting has been divided into focused categories. Each category isolates duplication issues specific to node identity, radio cells, IP allocation, or hardware components.

#### Duplicate Node Report

Identifies repeated or conflicting node entries based on:

- Same **Node ID**

- Same **Node Name**

This ensures each network node is uniquely represented without duplication.

## 17.4 Nomenclature Validation Report

MW /UBR Node should follow Vendor & circle specific nomenclature so report should show node count where nomenclature rule not followed:

#### Audit Status:

|**Metric**|**Value**|**Status**|
|---|---|---|
|Total Nodes Audited|150|-|
|Compliant Nodes|135|✓|
|Non-Compliant Nodes|15|⚠|
|Compliance Rate (%)|90%|Good|
|Last Audit Date|2025-12-15|-|
|Next Audit Due|2026-03-15|-|

#### Non-Compliant Nodes Detail:

|**Node** **ID**|**Node Name**|**Current** **Name**|**Expected** **Format**|**Issue** **Type**||**Audit** **Date**|**Status**|
|---|---|---|---|---|---|---|---|
|MW- KK- 002|KK_MW_002|KK_MW_002|KK_MW_002|Hyphen missing||2025- 12-31|In Progress|
|MW- KK- 003|KK_OLD_003|KK_OLD_003|KK_MW_003|Legacy format||2025- 12-25|Pending|
|MW- CE- 005|CE_050_test|CE_050_test|CE_MW_050|Invalid characters|Team A|2026- 01-15|Open|

## 17.5 Hardware Validation Report

|Validation rem Below Are rep|arks will be categories as men ort will showcase as Hardware|tioned in rested Vendor FRS. validation reports,||
|**Attibt**|||**Sl**|
|**rue** **Name**|**Sample Value**|**Sample Value**|**ampe** **Value**|
|Circle|MH|GJ|WB|
|Node ID|MW-KK-001|MW-KK-002|MW-CE-001|
|Node Name|KK_MW_001|KK_MW_002|CE_MW_101|
|Node Type|Microwave|Microwave|Microwave|
|Board Type|IDU-Modem|IDU-Modem|IDU-Modem|
|Cabinet Index|Cabinet-A|Cabinet-A|Cabinet-B|
|Shelf Index|1|2|1|
|Slot Index|1|2|1|
|Index on Slot|Slot-01|Slot-02|Slot-01|
|Manufacturer|Ceragon|Ceragon|Ceragon|
|Node Category|MW|Ceragon|UBR|
|Issue Category||||
|Subcategory||||
|Validation Remarks|Valid - All parameters match inventory|Valid - Configuration verified|Mismatch - Board type differs from records|
|NMS IP||||
|NMS Name||||
|Insert Date||||
|Last Updated|2025-12-16|2025-12-16|2025-12-15|

|Audit Status|Passed Passed|Failed|
## 17.6 MW/UBR Links Validation Report

#### 17.6.1.1 MW link Audit Report

Below is Report structure for MW link Validation Report

|**Attribute**|**Sample Value**|
|---|---|
|Link ID|LK-MW-001|
|Link Name|KK-CE-01|
|Node1 ID|MW-KK-001|
|Node1 Name|KK_MW_001|
|Site1|KK-Site-A|
|Node1 Cabinet|Cabinet-A|
|Node1 Shelf|Shelf-1|
|Node1 Slot|1|
|Node1 Index on Slot|Slot-01|
|Node1 Port|Port-1|
|Node2 ID|MW-CE-001|
|Node2 Name|CE_MW_101|
|Site2|CE-Site-B|
|Node2 Cabinet|Cabinet-B|
|Node2 Shelf|Shelf-1|
|Node2 Slot|1|
|Node2 Index on Slot|Slot-01|
|Node2 Port|Port-1|
|EMS1/NMS1 IP|10.50.1.1|
|EMS1/NMS1 Name|NMS-KK-A|
|EMS2/NMS2 IP|10.60.2.1|
|EMS2/NMS2 Name|NMS-CE-B|
|Link NMS1 IP||
|Link NMS1 Name||
|Link NMS1 IP||
|Link NMS1 Name||
|Link Validation Remarks||
|Link Validation Sub remarks|Valid - All parameters match|
|Validation Status|Passed|
|Last Updated|########|

## 17.7 UBR links Audit Status Report:

|**Attribute** Link ID|**Sample Value** LK-MW-001|
|---|---|
|Link Name|KK-CE-01|
|Node1 ID|MW-KK-001|
|Node1 Name|KK_MW_001|
|Site1|KK-Site-A|
|Node1 Cabinet|Cabinet-A|
|Node1 Shelf|Shelf-1|
|Node1 Slot|1|
|Node1 Index on Slot|Slot-01|
|Node1 Port|Port-1|
|Node2 ID|MW-CE-001|
|Node2 Name|CE_MW_101|
|Site2|CE-Site-B|
|Node2 Cabinet|Cabinet-B|
|Node2 Shelf|Shelf-1|
|Node2 Slot|1|
|Node2 Index on Slot|Slot-01|
|Node2 Port|Port-1|
|EMS1/NMS1 IP|10.50.1.1|
|EMS1/NMS1 Name|NMS-KK-A|
|EMS2/NMS2 IP|10.60.2.1|
|EMS2/NMS2 Name|NMS-CE-B|
|Link NMS1 IP||
|Link NMS1 Name||
|Link NMS1 IP||
|Link NMS1 Name||
|Link Validation Remarks||
|Link Validation Sub remarks|Valid - All parameters match|
|Validation Status|Passed|
|Last Updated|########|

Note: In case of MW ignore the HW & SW version validate remarks.

UBR link report:

## 17.8 Planned vs Configured MW/UBR Link Report:

This report provides a comparison between **planned MW/UBR links in MIDS** and **configured links available in the NMS dump** . The base dataset for this report shall be the **MIDS MW LB report** , considering only links that have reached **AT Accepted, Soft AT Accepted, or TS Completed** & **Upgrade Completed** status in MIDS. The report shall validate whether all **planned and accepted MW/UBR links** are correctly **configured and visible in the NMS dump** for the corresponding Site IDs. **Matching & Validation Logic** • Only MW/UBR links with MIDS Plan Status as **AT Accepted** , **Soft AT Accepted** , or **TS Completed** shall be considered.

- MIDS HOP Will be baseline for Validation.

- MIDS HOP will be Unified as HOP TYPE contain Eband or not Contain EBAND. **Case1** : IF any HOP ID +Manufacturer have two or more links with above mentioned Plan status & than Take one latest link w.r.t plan released date with HOP Type contain value as E BAND or E-BAND &  Take 2nd link from rest HOP TYPE with latest Plan released date.

So two link will be consider as Planned links to match with NMS discovery HOPs.

**Case 2:** AFTER CASE1 Identification take Upgrade Completed links under both category links i.e E-Band or non E-Band HOP Type if any HOP ID matched & its Plan release date is greater than Case1 deleted HOP ID than take value  Configuration of below mention attributes from Upgrade Completed latest Upgrade Completed date.

- Frequency RX

- • Frequency TX • Channel Spacing

- ACM Max Modulation as Modulation

- HOP Type= if HOP Type Value is SOFT DC than check Polarization value if only V or H than HOP TYPE = (1+0)DC ,& For  Polarization is V+H or H=V than HOP TYPE= XPIC+DC .

IF HOP Type value is SOFT XPIC than value will be XPIC only.

- Link matching between MIDS and NMS shall be performed using the following composite keys:

   - **MIDS:** HOP ID + Manufacturer

   - **NMS:** Link ID (Site A–Site B or Site B–Site A) + Manufacturer

|SOFT DC|1+0|
|1+0 DC|1+0|
|XPIC+DC|2+0 XPIC|
|HARD UPGRADE XPIC|2+0 XPIC|
|E-BAND SDB|1+0(EBAND)|
|E-BAND SDB(NEW)|1+0(EBAND)|
|SOFT XPIC|2+0 XPIC|
|E BAND|1+0(EBAND)|
|D-XPIC|4+0 XPIC|
|E-BAND SDB(EXISTING)|1+0(EBAND)|
|D-XPIC+DC|4+0 XPIC|
|MIMO|MIMO|

- Based on a successful match of both site combinations, the **NMS presence and status** of the corresponding MIDS MW/UBR link shall be derived.

#### Report Outcome

- The report shall highlight the **count of planned links** that are:

   - Present in NMS

   - Missing in NMS

   - Mismatched (partial or incorrect configuration).(Hop type, Frequencies and MW chassis)

- Separate report views shall be generated for **MW links** and **UBR links** to maintain domain clarity.

Report Format:

|**Attribute Name**|**Logic**|
|---|---|
|Planned link Plan ID|MIDS Plan ID|
|Planned HOP ID|HOP ID respected to MIDS Plan ID|
|Planned HOP Site A|MIDS HOP Site A Value|

|Planned HOP SiteA Lat/Long|MIDS HOP SIteA Lattitude /longitude Value|
|---|---|
|Planned HOP Site B|MIDS HOP Site B Value|
|Planned HOP SiteB Lat/Long|MIDS HOP SIteB Lattitude /longitude Value|
|Planned HOP Type|MIDS Plan HOP Type|
|Planned HOP MW Chasis SiteA|MIDS Special Cases Model mention under MW Chasis SiteA if not found than Value of SiteA BBU/MW/CEN/MUX column & matched with NMS MW link Equipment 1 Model name|
|Planned HOP MW Chasis SiteB|MIDS Special Cases Model mention under MW Chasis SiteB if not found than Value of SiteA BBU/MW/CEN/MUX column & matched with NMS MW link Equipment 2 Model name|
|Planned HOP Manufacturer|MIDS Plan HOP Manufacturer|
|Planned HOP NMS Status|if MIDS HOP Unique key match with NMS link HOP KEY than value will be "Matched"else"Not Matched"|
|Planned HOP TX Frequency|Matched HOP SiteA Frequency|
|Planned HOP RX Frequency|Matched HOP SiteB Frequency|
|Matched NMS HOP ID||
|Matched NMS HOP Name||
|Planned vs Configured HOP SiteA Node Model|Matched HOP NMS Site A Model Name|
|Planned vs Configured HOP SiteB Node Model|Matched HOP NMS Site B Model Name|
|Validation Remarks|Mentioned the Mismatched details|

## 17.9 IP data Report

|**Node IP**|**Sub** **net**|**Vla** **n**|**Node**|**Node**|**Site**|**Node**|**EMS/NM**|**EMS/NMS**|**IP Data**|
|---|---|---|---|---|---|---|---|---|---|
|**Address**|**mas** **k**|**ID**|**ID**|**Name**|**ID**|**Category**|**S IP**|**Name**|**Remarks**|

## 17.10 MW / UBR Audit — Implementation Note

Transport audits apply the same rule families to microwave and UBR elements. The MW link audit validates linklevel parameters and planned-vs-configured consistency; the UBR link audit applies equivalent checks to ultrabroadband radio links. Findings feed the dashboard and the per-report views in the same way as the RAN audits.

_Figure: Transport — Microwave Link Audit findings (live tool)._

# 18 Dashboards

## 18.1 RAN Dashboard

The RAN Dashboard serves as the single monitoring interface for RAN Inventory, Audit, and Site-to-Node-to-Cell Hierarchy. It enables users to track real-time validation results, anomalies, and performance insights. The dashboard supports multi-level drill-down from PAN India → Circle → NMS → Site → Node → Cell, with dynamic filters for Vendor, Technology, Date Range, and Audit Type.

Data can be viewed at PAN India, Circle, Vendor, and Domain levels to support different operational teams.

### 18.1.1 Dashboard Modules

**1. NMS Discovery (%):**

Displays the percentage of NMS processed on the current date versus the total NMS count listed in the static reference sheet. Formula: NMS Processed on Current Date / Number of NMS listed in Static Sheet. On-click drilldown shows Total NMS, Today Updated NMS, Not Updated NMS, and New Discovered NMS counts with NMSlevel tabular detail.

#### 2. Site Discovery:

Displays the total unique Site ID count derived from all domains. On-click drill-down provides breakdowns including Total Site ID Count, Site ID Updated per Accepted Nomenclature, Site IDs with Non-Uniform Nomenclature, Sites with No GPS Detail, and Removed Sites.

#### 3. Node Discovery:

Displays the total count of all node types (eNodeB, BTS, gNodeB, SRANBs, IDU, Router, etc.) discovered in the current NMS discovery cycle. On-click drill-down provides RAN-specific node counts including Total Node Count, New Nodes Added, Updated Node Count, Node Name Correction Count, Non-Uniform Nomenclature Node Count, No Cell Mapped Node Count, and Orphan Node Count.

#### 4. Cell Discovery Count:

Displays the total unique Cell ID count across all technologies (2G, 4G, 5G) in Lacs. Provides per-technology breakdowns (4G and 5G separately), with drill-down showing Unique Cell Count, Newly Added Cells, Updated Cell Names, Cells with Inconsistent Nomenclature, Cells Missing EARFCN, Cells Missing TAC, and Missing Cellto-RU Mapping.

#### 5. HW Inventory Discovery:

Displays the total unique hardware inventory count for boards in Lacs. On-click drill-down provides Total Inventory Count, Updated Inventory Count, Removed Inventory Count, and New Discovered Inventory Count, with circlewise and vendor-wise breakdowns.

#### 6. 2G, 4G and 5G Anomalies:

Bar chart visualization of anomalies by technology. Includes Total count (current date) and Consistent count (issues persisting for the last 3 weeks, configurable). Anomaly types covered include Duplicate Node, Duplicate 4G/5G/2G Cell, Missing EARFCN, Missing Cell-to-RU Mapping, Missing GPS in Node, and SRAN/2G BTS Compliance.

#### 7. Network IP Validation Report:

Validates all plane-wise IP assignments across 2G, 4G, and 5G nodes. Verifies destination core mappings (SGW for User Plane and MME/AMF for Control Plane), VLAN consistency, gateway alignment, and subnet definitions.

## 17.1 Dashboard Overview

The dashboard serves as the single monitoring interface for **RAN Inventory, Audit, and Site-to-Node-to-Cell Hierarchy** , enabling users to track real-time validation results, anomalies, and performance insights.

On Click of each subsection of NMS a new tab will open which showcase report view as per Domain categorization e.g RAN, MW etc with ALL section too. Each Domain Section will have tabular view of NMS list with detail mention in FRD **Section INV-01** jon 8 cm = aan — ‘ Reporting Format: - **Circle EMS IP EMS Name Vendor Insert Date Update Date** a **2.Site Discovery =Total unique site ID count**

Site element details mention in FRD **INV-02 Site Section** making unique with respect to all domains.

**Unique Sites** will be considered on Basis of Unique Site name as per given Rules in Site Matching Sheet. Site with minimum any one domain inventory mapped should be consider only.

After clicking the Site Discovery tab new section will be displayed which will showcase below category detail ,also below count will be showcase as per circle and domain wise Filter option.

- a. **Total Site ID Count** : Number of Sites Total discovered in NMS discovery.

- b. **Site ID Updated w.r.t Accepted Nomenclature** : Site Name w.r.t same Node ID updated Where Site Name is change as per Node Name correction.

- c. **Site ID count w.r.t Non Matched Nomenclature:** Site ID Created but Node Name still not in agreed Nomenclature format w.r.t vendor document.

- d. **SITE ID Discovered with Non uniform Nomenclature :** Site ID Count Which are discovered with Non structure RAN Node Nomenclature.

- e. **SITE ID with No GPS Detail:** Unique Site ID Count Where Parent Node Not having GPS Parameter Values

- f. **SITE ID Removed** : Unique Site Count where RAN Node Deleted & No inventory mapped currently.

- = Total Count of Nodes i.e eNodeB, BTS, gNodeB , SRANBs, IDU, Router etc. discovered in current date NMS discovery

After clicking the Node Discovery tab new section will be displayed which will showcase Domain wise tab along with count,

After clicking the RAN tab under Domain wise Discovery tab new section will be displayed which will showcase given below details for RAN

**Unique RAN Node Count:** Unique Node ID count which are processed in ALL NMS Dump irrespective of vendor. Also, Node will be further divided into its different Node Type such as BTS, eNodeB, gNodeB, SRANBs. RAN Node Count will be counted as below:

- a. **Total Node Count:** Unique Node Count available in NETIQ

- b. **Node Count New Added after last Processed Dump** : Node Count which are added after processing of current NMS Dump.

- c. **Updated Node Count** : SranBs Node Count Where Any technology Node Name Updated from previous Processed Dump w.r.t same NODE ID.

- d. **Node Name Correction Count** : Unique Node ID count where Node Name has been Corrected in current Dump as per Planned Format from Incorrect format which was available in previous processed dump.

- e. **Non uniform Nomenclature Node Count** : Unique Node ID where Still Node Name is not as per planned format.

- f. **No Cell Mapped Node Count** : Unique Node ID count where No Cell Node Mapping has been found in Completed Processed Dump.

- g. **Orphan Node Count** : Unique Node Count which are available in NMS Dump but they dont have Physical inventory or their cell under the dump.

Reporting Format: -

#### Note: BTS (Node) also needs to be added in the same report. The reporting format will remain the same. eC Cell Discovery Count:

**= Total all technologies Cell count in Lacs**

**Cell Count:** The total number of unique Cell IDs processed across all NMS dumps, regardless of vendor. The cell count will be displayed separately for 2G, 4G and 5G networks. Further breakdowns will be provided under the cell count section circle wise along with vendor details

- a. **Unique Cell Count** : Total number of distinct Cell IDs parsed by NETIQ.

- b. **Newly Added Cells** : Count of cells added since the last processed dump.

- c. **Updated Cell Names** : Instances where cell names have been modified for the same Cell ID.

- d. **Cells with Inconsistent Nomenclature** : Count of Cell IDs using non-standard or irregular naming conventions.

- e. **Cells Missing ERFCN** : Number of unique Cell IDs without an assigned EARFCN.

- f. **Cells Missing TAC** : Number of unique Cell IDs where the TAC is not assigned.

- g. **Missing Cell to RU mapping** : Number of unique Cell IDs having missing cell to RU mapping.

be 2. **2G Cell count** also needs to be added in the **green colour** as mentioned. After clicking on **2G Cell, 4G** ee **Cell, or 5G Cell** , the corresponding reporting view will be displayed.

=Unique HW inventory count for boards in lacs discovered in current date NMS dump mention in FRD **INV-03 Inventory Audit – Node Type** making unique with respect to all domains.

> **Note: BTS (Node) also needs to be added in the same report. The reporting format will remain the same.** | **Node Distribution Bar chart will be showcase as given below** All domain node types will be processed in NETIQ as per given below sample case with respect to different node types such as BTS, = enodeb, sranbs, IDU etc.

#### 2G, 4G and 5G Anomalies:

Bar chart view for different types of anomalies for 2G, 4G and 5G will be showcase as mentioned in below sample cases which can be configurable as PAN India, Vendor wise or circle wise

Anomalies will be given below and can be customisable with separate technology wise issue which will contain total and consistent count graph:

Total count will be total count available in Current date

Consistent count will be issue with are consistent from last 3 week and it can be customized as per requirement as customer can ask use consistent as 1 week or 5 days etc.

Duplicate node, Duplicate 4G Cell, Duplicate 5G cell, Missing Earfcn in 4G and 5G cell Missing Cell to RU

Mapping for 4G and 5G cell, Missing GPS in node, Duplicate 2G Cell , SRAN and 2G BTS Compliance report. ee

#### Network IP Validation Report – 2G, 4G & 5G:

In this audit, all plane-wise IP assignments are validated across 4G and 5G nodes to ensure each interface carries the correct and non-conflicting IP information. The report verifies destination core mappings (SGW for User Plane and MME/AMF for Control Plane), VLAN consistency, gateway alignment, and subnet definitions. Any deviation such as duplicate IP usage, missing gateway, missing VLAN association, or incomplete core destination attributes is flagged for correction to maintain full routing integrity across the RAN-to-Core transport path.

**Note: BTS (Node) IP also needs to be added in the same report. The reporting format will remain the same.** The **IP details for 2G** , including **M-Plane and ABIS IPs** , will be considered as part of the **audit** , and the reporting will be reflected in the **Network IP Audit** . **Domain wise DATA and reporting:** Domain wise data will be showcase as mentioned in below sample data having data and reporting for the particular domain

If we select RAN TAB it will be further Open as RAN domain data containing data for BBTS, enodeb, sranbs, 4G cell, 5G cell and 2G cell count and on further click it will showcase the report

**Note: BTS (Node) and Cell 2G also needs to be added in the same report. The reporting format will remain the same.**

#### Cell Inventory Overview

Here, we present the complete 4G and 5G cell inventory on a circle-wise basis, providing full visibility of all deployed cells. This view allows users to quickly observe the total cell distribution across both technologies and understand overall deployment volume per circle.

#### De Note: Cell 2G also needs to be added in the same report. The reporting format will remain the same.

#### AI Inference Overview

In this audit, the Site ID is assessed using AI-based inference and then cross-validated against node-level and cell-level definitions to ensure that every cell under the same node follows a consistent and correct Site ID structure. Any deviation from the standardized Site ID format — including those auto-generated through AI inference — is identified and highlighted for corrective validation.

|**Validation Area**|**Total Checks**|**Passed**|**Failed**|**Pass %**|
|---|---|---|---|---|
|Duplicate Data|120|110|10|92%|
|MissingClasses/Attributes|150|140|10|93%|
|Nomenclature Validation|100|95|5|95%|
|Hardware & Cabinet Info|80|78|2|97%|
|Site ID Mapping|90|85|5|94%|
|GPS Validation|70|65|5|93%|
|Cell-to-RU Mapping|60|55|5|92%|

## 18.2 MW Dashboard

The MW Dashboard provides real-time visibility into the inventory and stability of the transmission network. It categorizes assets into Microwave (MW), Unlicensed Band Radio (UBR), or Both, enabling operators to distinguish between licensed high-priority links and cost-effective unlicensed backhaul.

The Network View is a visual, element-centric dashboard that represents the MW/UBR network as an interactive logical topology. It organizes the network around five main elements: NMS, Site, Node, HW Inventory, and Transmission Links. From this view, users can see the overall health status using visual indicators (Healthy / Warning / Critical) and drill down to detailed configuration and anomaly data.

#### Network View Concept

The **Network View** is a **visual, element-centric dashboard** designed to represent the MW / UBR network as an **interactive logical topology** rather than raw tables or reports. It provides a **single-screen understanding of network inventory health, connectivity, and anomalies** , enabling faster analysis and decision-making. The Network View organizes the network around **five main elements** :

- **NMS**

- **Site**

- **Node**

- HW Inventory

- **Transmission Links**

Each element is clearly classified under **MW** , **UBR** , or **Both** , allowing users to immediately understand **domain ownership and impact** .

From the first screen, users can see the **overall health status** of the network using intuitive visual indicators (healthy, warning, critical). On selecting any element, the view dynamically highlights **only the relevant anomalies** , while suppressing unrelated data. This ensures users focus on **what is wrong, where it is wrong, and how much of the network is impacted** .

The Network View acts as a **starting point for all audits** , allowing seamless drill-down from high-level elements to detailed configuration, NMS anomalies ,MIDS vs NMS mismatches, and capacity deviations. It transforms complex MW / UBR inventory data into a **clear, actionable, and customer-friendly visualization** , making it ideal for **planning reviews, operational audits, and management reporting** .

**Data can be showcase as PAN India wise, circle wise, Vendor wise and Domain wise so that it can be viewed by different teams as per their requirements**

### 18.2.1 MW Dashboard Modules

The MW Dashboard includes the following key modules: • NMS Discovery (%): Same logic as RAN dashboard — calculates processed NMS vs total NMS from static sheet.

   - Site Discovery Count: Displays total unique site counts derived from RAN, MW, and UBR domains with breakdowns (New MW Sites, RAN with MW/UBR Sites, Standalone MW/UBR Sites, Deleted Sites, Sites with Non-Uniform Nomenclature, Standalone MW Sites with No Lat/Long). A three-pillar Health Score is displayed: Nomenclature Accuracy, Geospatial Integrity, and Cross-Domain Sync.

   - • Node Discovery: Showcases unique MW and UBR node counts separately, with filter options for Circle selection and vendor classification.

   - • HW Inventory: Displays board-level inventory counts with validation remarks per node, including Total, Updated, Removed, and Newly Discovered counts.

   - Transmission Links: Provides separate link counts for MW and UBR domains, with breakdowns for Newly Added Links, Updated Links, Modified Links, Degraded RSL Links, Orphan Links, and Links with No Traffic.

   - • Vendor-wise Node Distribution: Stacked bar chart showing node distribution across equipment vendors (Nokia, Huawei, Ericsson, Cambium, Ceragon) with MW vs UBR segregation.

   - • HOP Type Distribution: Tabular and graphical view of link counts by HOP type (1+0, 2+0 XPIC, 4+0 XPIC, MIMO, E-Band, etc.) with circle-wise filtering.

   - • Capacity-wise HOP Categorization: Classifies links into capacity buckets (0–250 Mbps, 251–500 Mbps, 501 Mbps–1 Gig, 1–2 Gig, 2–4 Gig) based on calculated maximum capacity using channel spacing, modulation, and efficiency factor.

   - • Node Management IP Version Distribution: Donut/Pie chart classifying nodes by IP protocol (IPv4, IPv6, Dual-Stack, Missing IP).

   - Planned vs Configured: Compares planned links from MIDS against NMS deployment, highlighting Deployed & Matched Links, Planned but Not Deployed, Deployed but Not Planned, and Config Mismatch Links. Calculates Deployment Compliance %.

   - • AI Inference on RAN/MW Data: Showcases AI-driven predictions for RAN Node behavior and MW Capacity Utilization based on historical trends.

   - • Audit Insight: Highlights key audit metrics including Missing Txn Links, Non-Matched Frequency HOPs, Non-Matched Channel BW HOPs, Orphan Nodes, Orphan Txn Links, Duplicate Nodes, and Orphan RAN Sites.

Below Count will be showcase as per Specific domain or All Domain data with Circle categorization as Pan India or Specific or multiple circle Selection

#### 18.2.1.1 NMS Discovery (%)

Total Updated NMS will be showcase as percentage (Percentage will be calculated with total available NMS available in Static sheet **Reporting and Attribute Details”** excel identify as **Total OSS/NMS Count** vs current date updated NMS.

= NMS Processed on Current Date / Number of NMS list mentioned in Static sheet

After clicking the percentage tab new section will be displayed below which will showcase Total count along with Domain wise count with will give below detail, also below count will be showcase as per Manufacturer Filter option. **Total OSS/NMS =** 150 **Today Updated NMS** = 98 **Not Updated NMS** = 6

**New Discovered NMS** =(We will check if any new NMS file is available in today report which was not discovered last day)

On Click of each subsection of NMS a new tab will open which showcase report view as per Domain categorization e.g RAN, MW etc with ALL section too.

Each Domain Section will have tabular view of NMS list with detail mention in FRD **Section INV-01**

#### Sample UI:

#### Reporting Format: -

|**Attribute** a |**Description** es|**Expected Values** |
|---|---|---|
|Circle  a |Circle mapped to the NMS  |AP,BR  |
|Vendor re|OEM mapped to the NMS IP ee|Ericsson, Huawei, Nokia, Ceragon eee|
|NMS IP  |IP address of the NMS     |10.15.224.1    | |
|NMS Name  |Logical name of the NMS from reference file  | |EricENMAP1  | |
|NMS Last Updated Date   |Date on which the last valid NMS dump was processed  e  |10-09-2025  eee   |
|NMS Current Dump Size  rr a|Dump size for the current discovery cycle  e |15 GB   e ee |
|NMS Last DumpSize  |Dumpsize from the previous successful discovery   ||14 GB   |
|_18.2.1.2 Site Discovery_ **=Total unique site ID co**|_Count_ **unt**||

Site element details mention in FRD **INV-02 Site Section** making unique with respect to all domains. The system shall display **unique Site ID counts** derived using the **approved Site Matching & Nomenclature rules** this Site Count will be Unique Sum of RAN , MW & UBRderived Sites.

For Non Matched RAN Sites Lattitude & Longitude values will be fetch from MIDS Application MW LB Report & UBR LB reports , SiteA or SiteB name of HOP. **Site Count Breakdown** • **Total Unique Site ID Count** Total number of distinct MW / UBR /Ran or all other domain sites discovered in NMS .

- • **New MW Sites Added** Sites newly discovered when compared with the previous processed NMS dump & not discovered in RAN also previous.

- • **RAN with MW/UBR Sites:** Sites where the Site ID was updated due to Node name correction or normalization in MW/UBR & same Site discovered from RAN Dump.

   - **Standalone MW/UBR Sites** .

   - Sites where No Ran Node Identified & discovered from MW node Correct Nomenclature.

   - • **Standalone RAN Sites** Sites Where NO MW/UBR /Wireline node identified but only RAN Node present.

   - • **Deleted Sites** Sites removed due to deletion of the parent node and absence of any mapped inventory.

   - • **Site ID Corrected as per Accepted Nomenclature** Site IDs corrected from an invalid or legacy format to the approved naming convention.

   - • **Site ID with Non-Uniform Nomenclature** Sites discovered with non-standard or inconsistent naming formats.

- **Standalone MW Site with No Lat long:** Sites Count where no Lat long identified after validation from RAN GPS & MIDS planning data.

- **Section 1: Site Health Score (Quantitative Metrics)**

The Health Score provides a high-level percentage reflecting the reliability of your site data. It is divided into three core pillars:

- **Nomenclature Accuracy (98%)** : Measures how many discovered Site IDs strictly follow the approved naming convention. A high score here indicates that the normalization engine has successfully corrected legacy formats.

- • **Geospatial Integrity (71%)** : This metric is currently low because it is penalized by the **10,686 sites** identified as "Standalone MW with No Lat/Long." It represents the percentage of sites with valid GPS coordinates.

- • **Cross-Domain Sync (92%)** : Measures the consistency between the NMS discovery and the RAN database. It highlights how well the transmission sites align with the radio access network records.

Sample UI view;

Report format : Below report will be accessed by user on click of above categories & report will showcase specific categories sites.

|**Attribute**|**Sample Value**|**Logic**|
|---|---|---|
|Circle|GJ|Circle ID|
|Site ID|865393_GJ|Site ID derived from MW Node & RAN report|
|Site Source|Both|Addition for MW as if not available in Ran than either MW Node or UBR Node or MW+UBR Node|
|Domain|RAN+MW+UBR|If Site Available in RAN & MW/UBR Both than its will be RAN+MW , else if present only in RAN than RAN or if present only in MW/UBR than if will be "MW" or if onlyUBR than value will be UBR|
|Site Category|BTS|If SiteID having RAN+MW/UBR than its “BTS Site” , IF Site ID not Found in RAN but have MW+UBR or MW only than Standalone MW , if  Site ID having only UBR Node than Standalone UBR.|
|Latitude|21.1680654|Lattitude value w.r.t Site ID|
|Longitude|73.0091009|longitude value w.r.t Site ID|

|Location Source|GPS|if Site Already drived from RAN than take value from RAN Site Report , Location Source Value. If Site ID derived from MW /UBR & Found in MIDS than value will be MIDS else value will be  "Not Found"|
|---|---|---|
|EMS/NMS IP|10.81.82.149|if Site Source value is RAM+MW/UBR or RAN+MW or MW than value will be respective MW NMS IP if RAN+UBR or UBR onlythan UBR NMS IP else B|
||Bharti-India-||
|EMS/NMS Name|Nokia-GUJ12||
|Site Status|Standalone MW|Value asper above mention criteria|
|Insert Date|02-12-2025|First Date when Site Discover in NETIQ|
|Update Date|19-12-2025|Last Date when Site Update in NETIQ|

#### 18.2.1.3 Node Discovery

The system shall Showcase separate **unique MW & UBR node counts** across all NMS dumps, independent of their respective vendor. Node counts shall be further classified based on **node role and technology** (e.g., MW Node, UBR Node). Node Count will be Showcase as per Vendor & Its NMS  so filter option should be available to categories with Circle selection.

#### Node Count Breakdown

- **Total Node Count**

Total number of unique MW / UBR Node IDs processed.

- **Newly Added Nodes**

Nodes discovered in the current dump but not present in the previous processed dump.

- **Updated Node Count**

Nodes where one or more attributes (name, model, configuration) changed since the last dump.

- **Node Name Correction Count**

Nodes whose names were corrected to align with the planned naming format.

- **Nodes with Non-Uniform Nomenclature**

Nodes still using non-standard naming conventions.

- **Nodes with No Link / Connection Mapping**

Nodes without any MW link or Other node Connection in the processed dump.

- **Orphan Node Count**

Nodes present in NMS but lacking physical inventory & having Logical interface Config. Or MW Links.

- **Duplicate Nodes**

Nodes will be consider any nodes where either node id or Node name are same with different combination of node id or node name. This count will be further showcase as Node ID Duplicate count Node Name Duplicate Count

#### Sample UI

|**Report Structure: **|||
|---|---|---|
|**Attribute **|**Sample Value **|**Logic **|
|Circle|GJ|CircleIDof Node|
|Node ID|10.12.23.40_GJ|Node ID derived from respectiveVendor FRS|
|Node Name|ABCD|Node Name Discover from NMSDump|
|Node Type|IP-20C|Node Model Value as Per Dump|
|Manufacturer|Ceragon|Vendor name of Node|
|Node IP Address|10.12.23.40|IPaddress of Node|

---|
|Node MAC Address|Mac address as per discoveredin Dump|
|Site ID ABC_GJ|SiteIDof Node|
|SW Version|SW Version as derived from Dump|
|HW Version|SW Version as derived from Dump|
|Node Category MW|As per derived from DUMP|
|Validation Remark|Column show only for Duplicate Name & Duplicate Node ID (as per duplicate node report)|
|Validation Sub-Remark|(as per duplicate node report)|
|EMS/NMS IP 10.123.23.135|NMS IP from Which Node discovered|
|EMS/NMS NAME Ceragon Netmaster|NMS NAME from Which Node discovered|
|Insert Date 10-12-2025|Discovery Date when it discoveredfirstin NETIQ|
|Update Date 10-12-2025|Discovery Date when it discoveredlastin NETIQ|

#### 18.2.1.4 HW Inventory:

=Unique HW inventory count for boards in lacs discovered in current date NMS dump mention in FRD **INV-03 Inventory Audit – Node Type** making unique with respect to all domains.

After clicking the HW Inventory Discovery tab new section will be displayed which will showcase given below details along with count circle wise and vendor wise and Domain specific Board types

**Total Inventory Count =** 150 **Updated Inventory Count** = 98 **Removed Inventory Count** = 6

**New Discovered Inventory Count** =(We will check if any new Board is available in today report which was not discovered last day)

**Missed Sr Number  Count** : Need to Count those boards only which are discovered from vendor Dump file not created default.

|**Attribute Name**|**Sample Value**|
|---|---|
|Node ID|MW-KK-001|
|Node Name|KK_MW_001|
|Node Type|Microwave|
|Board Type|IDU-Modem|
|Cabinet Index|Cabinet-A|
|Slot Index|1|
|Index on Slot|Slot-01|
|Validation Remarks|Valid - All parameters match inventory|
|Validation Sub||
|Remarks|Valid-All parameters|
|Last Updated|2025-12-16|
|Audit Status|Passed|

#### 18.2.1.5 Transmission Links:

#### Below view is for MW Links

**= Total Unique links** discovered in respected circle or Pan india .

#### Link Count Breakdown

- **Total Unique Link Count** Distinct MW / UBR links identified across all NMS dumps.

- **Newly Added Links**

Links discovered for the first time in the current dump.

- **Updated Links**

Links Count which are present previously & Updated as per current dump.

- **Modified Links Count** :

Links where Link id is not change but any parameters change in below paramters,

- Degrade RSL Links.

Links where below parameters range lies under range of -85<->-100 and showcase below parameters in open dashboard

Node1 Max Rx Power(24-Hour) Node2 Max Rx Power(24-Hour) Node1 Min Rx Power(24-Hour) Node2 Min Rx Power(24-Hour)

- **Orphan Links**

Links where any one endpoint node or interface is missing.

- **Links with No Traffic**

Links where No Vlan Identified on any one of interface.

**MW Report View:**

|**Attributes**|**Sample Value**|
|---|---|
|CIRCLE|MH|
|LINK ID|10.120.184.183_MH-1-1-0-0-1_10.120.184.182_MH-1-1-0-0-1|
|LINK NAME|MA4085_MH-ROM1107_MH|
|EQUIPMENT 1 MODEL|IP-20C|
|EQUIPMENT 2 MODEL|IP-20C|
|NODE NAME 1|MA4085|
|NODE NAME 2|ROM1107|
|VENDOR|Ceragon|
|SITE 1|MA4085_MH|
|SITE 2|ROM1107_MH|
|VLAN|13,132,171,201,2964,2965,31,3110,3111,3112,3113,376,3768,3769,3770,4093,4094,542,550, 570,589,95-|
|NE 1 ID|10.120.184.183_MH|
|NE 2 ID|10.120.184.182_MH|
|NE1 CABINET INDEX|1|

---|
|NE1 Shelf INDEX|1|
|NE1 SLOT|0|
|NE1 INDEX ON SLOT|0|
|NE1 PORT|1|
|IF BOARD 1|slot_radio_1|
|NE2 CABINET INDEX|1|
|NE2 Shelf INDEX|1|
|NE2 SLOT|0|
|NE2 INDEX ON SLOT|0|
|NE2 PORT|1|
|IF BOARD 2|slot_radio_1|
|LINK TYPE|Ceragon_Link|
|LINK||
|CONFIGURATI ON|1+0|
|FREQ||
|CHANNEL TX|15033|
|FREQ||
|CHANNEL RX|14613|
|FREQ BAND|15|
|CHANNEL||
|SPACING|56|
|MODULATION|2048 QAM|
|ETHERNET||
|CAPACITY|503.9|
|TOTAL LINK CAPACITY|503.904|
|HIGHEST||
|MODULATION NODE 1|2048 QAM|
|HIGHEST ||
|MODULATION||
|NODE 2|2048 QAM|
|LOWEST||
|ORDER AM NODE 1|4 QAM|
|LOWEST ||
|ORDER AM NODE 2|4 QAM|
|Node1 Max Rx||
|Power(24-Hour)|-98|
|Node2 Max Rx||
| Power(24-Hour)|-98|
|Node1 Min Rx||
|Power(24-Hour)|-86|

|Node2 Min Rx Power(24-Hour)|-86|
|---|---|
|AGG LINK ID|MA4085_MH-ROM1107_MH_Ceragon_15|
|AGG LINK||
|DETAILS||
|Insert Date|2/18/2026|
|UpdateDate|2/18/2026|

#### Report view:

#### Below View of UBR links :

**= Total Unique links** discovered in respected circle or Pan india .

#### Link Count Breakdown

- **Total Unique Link Count**

Distinct MW / UBR links identified across all NMS dumps.

- **Newly Added Links**

Links discovered for the first time in the current dump.

- **Updated Links**

Links Count which are present previously & Updated as per current dump.

- **Modified Links Count** :

Links where Link id is not change but any parameters change in below paramters,

- Degrade RSL Links.

- **Orphan Links**

Links where any one endpoint node or interface is missing.

- **Links with No Traffic**

Links where No Vlan Identified on any one of interface.

#### UBR Report format:

|**Main Report Attribute**|**Cambium Report Attribute**|**Radwin attribute**|
|---|---|---|
|Circle|CIRCLE|CIRCLE|
|Transmission Link ID|LINK_ID|LINK_ID|
|LINK_NAME|LINK_NAME|LINK_NAME|
|Node1_ID|NODE1_ID|NODE1_ID|
|Node1_Name|NODE1_NAME|NODE1_NAME|
|Site1|SITE1|SITE1_ID|
|Node1_Type|NODE1_TYPE|NODE1_TYPE|
|NODE1_DEVICE_MODE|w.r.t Node ID node name from node report|w.r.t Node ID node name from node report|
|NODE1_CABINET_INDEX|NODE1_CABINET_INDEX|NODE1_CABINET_INDEX|
|NODE1_SHELF_INDEX|NODE1_SHELF_INDEX|NODE1_SHELF_INDEX|
|NODE1_SLOT_INDEX|NODE1_SLOT_INDEX|NODE1_SLOT_INDEX|
|NODE1_INDEX_ON_SLOT|NODE1_INDEX_ON_SLOT|NODE1_INDEX_ON_SLOT|
|NODE1_PORT_INDEX|NODE1_PORT_INDEX|NODE1_PORT_INDEX|
|NODE2_ID|NODE2_ID|NODE2_ID|
|NODE2_DEVICE_MODE|w.r.t Node ID node name from node report|w.r.t Node ID node name from node report|
|NODE2_NAME|NODE2_NAME|NODE2_NAME|
|SITE2_ID|SITE2|SITE2_ID|
|NODE2_TYPE|NODE2_TYPE|NODE2_TYPE|
|NODE2_CABINET_INDEX|NODE2_CABINET_INDEX|NODE2_CABINET_INDEX|
|NODE2_SHELF_INDEX|NODE2_SHELF_INDEX|NODE2_SHELF_INDEX|
|NODE2_SLOT_INDEX|NODE2_SLOT_INDEX|NODE2_SLOT_INDEX|
|NODE2_INDEX_ON_SLOT|NODE2_INDEX_ON_SLOT|NODE2_INDEX_ON_SLOT|
|NODE2_PORT_INDEX|NODE2_PORT_INDEX|NODE2_PORT_INDEX|
|NODE_CATEGORY|NODE_CATEGORY|#N/A|
|FREQUENCY_TX|FREQUENCY_TX|FREQUENCY_TX|
|FREQUENCY_TX2|FREQUENCY_TX2|#N/A|
|FREQBAND|FREQBAND|#N/A|
|CHANNEL_SPACING|CHANNEL_SPACING|CHANNEL_SPACING|
|CHANNEL_SPACING2|CHANNEL_SPACING2|Extera column|
|UL_MODULATION|UL_MODULATION_MHZ|UL_MODULATION(MHz)|
|UL_MODULATION_2|UL_MODULATION_2_MHZ|Extera column|
|DL_MODULATION|DL_MODULATION_MHZ|DL_MODULATION(MHz)|
|DL_MODULATION_2|DL_MODULATION_2_MHZ|Extera column|
|AGGREGATION_LINK_ID|AGGREGATION_LINK_ID|not available in radwin|
|LINK_CONFIGURATION|LINK_CONFIGURATION|LINK_CONFIGURATION|

---|---|
|NMS_IP|NMS_IP|mismatch|
|NMS_NAME|NMS_NAME|mismatch|
|ODU1|ODU1|ODU1|
|ODU2|ODU2|ODU2|
|NODE2_BOARD|NODE2_BOARD|NODE2_BOARD|
|NODE1_BOARD|NODE1_BOARD|NODE1_BOARD|
|LINK_TYPE|LINK_TYPE|LINK_TYPE|
|ETHERNET_CAPACITY|ETHERNET_CAPACITY|ETHERNET_CAPACITY|
|TOTAL_LINK_CAPACITY|TOTAL_LINK_CAPACITY|TOTAL_LINK_CAPACITY|
|ANTENNA_GAIN|ANTENNA_GAIN|ANTENNA_GAIN|
|TX_POWER(dBm)|TX_POWER_DBM|TX_POWER(dBm)|
|TX_POWER_2_DBM|TX_POWER_2_DBM|#N/A|
|CAPACITY_LICENSE|CAPACITY_LICENSE|#N/A|
|UL_RSS(dBm)|UL_RSS_DBM|UL_RSS(dBm)|
|UL_RSS_2_DBM|UL_RSS_2_DBM|#N/A|
|DL_RSS(dBm)|DL_RSS_DBM|DL_RSS(dBm)|
|VLAN1|VLAN1|VLAN1|
|VLAN2|VLAN2|VLAN2|
|NMS_IP1|NMS IP of NE1 Node|NMS IP of NE1 Node|
|NMS_NAME1|NMS_NAME of NE1 Node|NMS_NAME of NE1 Node|
|NMS_IP2|NMS IP of NE2 Node|NMS IP of NE2 Node|
|NMS_NAME2|NMS_NAME of NE2 Node|NMS_NAME of NE2 Node|
|Link NMS IP|Cambium NMS IP where Link Present|Radwin NMS IP where Link Present|
|Link NMS Name|Cambium NMS IP where Link Present|Radwin NMS Name where Link Present|

#### Site Technology Distribution:

#### 18.2.1.6 VENDOR WISE NODE Distribution:

#### Purpose

The Vendor-wise Node Distribution graph provides a clear view of how MW / UBR nodes are distributed across different equipment vendors. This helps stakeholders understand vendor dependency, inventory balance, and operational impact at a glance.

#### Data Logic

- Input Source: NMS Node Dump

- Base Count: Unique Node IDs after applying de-duplication and normalization rules

- Classification: Nodes grouped by Vendor / Manufacturer

- Segregation:

   - MW

   - UBR

   - Both (MW + UBR, if applicable)

#### Graph Structure (Recommended)

- Chart Type: Stacked Bar Chart or Clustered Bar Chart

- X-Axis: Vendor Name (e.g., Nokia, Huawei, Ericsson, Cambium, Ceragon)

- Y-Axis: Node Count

- Legend: As per Selection of Toggle button

   - MW Nodes

   - UBR Nodes

What the Graph Shows

- Total nodes per vendor

- MW vs UBR split for each Circle

**Commented [AB1]:** Need to make it circle wise count

- Vendor dominance in specific circles (when filtered)

#### Drilldown Behaviour

- Click on a vendor bar → opens Node-Level Audit View

- • Show :Vendor specific Node report

   - Node list

   - Site mapping

   - Naming compliance

   - EMS association

   - `o` HW inventory health score

|**Report View:**||
|---|---|
|**Attributes**|**Sample Value**|
|CIRCLE|MH|
|NODE ID|2401:4900:84:44f4:0:eb9:0:147_MH|
|NODE NAME|MHUBRBOIHPSC0262|
|NODE TYPE|RW2000-Alpha INT|
|MANUFACTURER|RADWIN|
|NODE IP ADDRESS|2401:4900:84:44f4:0:eb9:0:147|
|NODE MAC ADDRESS|0015678808fd|
|SITE ID|BOIHPSC0262_MH|

|SW VERSION|5.1.60_b0011_Dec 29 2024|
|---|---|
|HW VERSION|710H|
|NODE CATEGORY|UBR|
|EMS/NMS IP|10.58.103.18|
|EMS/NMS NAME|Radwin-Manesar|
|INSERT DATE|2/18/2026 9:59|
|UPDATE DATE|2/18/2026 9:59|

#### 18.2.1.7 Transmission links HOP Type Distribution

This will showcase number of HOP type running in Network. Filter will be given on Circle wise or PAN INDIA, Also Can Showcase Tabular view of it on User Selection

#### Graph View:

#### Tabular View:

|**Circle** |**1+0**|**2+0 XPIC** |**4+0 XPIC**| **MIMO** **1**|**+0 (SA-Eband)** **1**|**+0 (SDB-Eban**|**d**|**)** **1+0(Eband**|**)** **Grand Total**|
|---|---|---|---|---|---|---|---|---|---|
|AP a |15313|2295|1|1|176|210|||17996|
|AS Po |6718 |579|||84|36|||7417|
|BR  fo |11875 |9388|102|50||||1088|22503|
|CN  Po |1731  |490 |2 |||||347 |2570 |
|DL  fo|4527 |375 |||374 |115 |||5391 |
|GJ  |11265  |2846 |2 |4 ||||797 |14914 |
|HP poo |3024  |143|||4|21|||3192|
|HR  **P**oo|3831  |2186|10|3||||177 |6207 |
|JK  |4008  |591 |22 |3 |41  |11  |||4676  |
|KK  |12435  |3031  |17  |6  |297  |192  ||922  |16900  |
|KL a |7221 |2646 |26 |||||145 |10038 |

|KO|833|2512||1|||346|3692|
|MH|14227|5944|35|35|||1028|21269|
|MP|13520|2269|114|3|||217|16123|
|MU|762|2620|13|16|||309|3720|
|NE|4929|281|||34|13||5257|
|OR|5859|3047||2|||216|9124|
|PB|4746|3402|14|2|||461|8625|
|RJ|9245|5953|356|30|302|322||16208|
|TN|11455|4232|221|15|||938|16861|
|UE|14167|8496|35|81|193|362||23334|
|UW|10842|3967|24|1|||582|15416|
|WB|7548|5470||3|||345|13366|
|Grand Tota|l 180081|72763|994|256|1505|1282|7918|264799|

|REport View **Attribute**|**Logic**|**Sample Value**|
|---|---|---|
|Circle|Circle ID|AP|
|Link ID|link Unique key|2401:4900:d0:40d4:0:182:0:542_AP-1- 1-0-0- 1_2401:4900:d0:40d4:0:182:0:543_AP- 1-1-0-0-1|
|Link Name|SiteA-Site B|HY1427-HY3213|
|Equipment 1 Model|Ne1 Model name/node type|WTM 4800|
|Equipment 2 Model|NE2 Model Name|WTM 4800|
|Vendor Name|Manufactrer Name|Aviat|
|Site 1|Site ID w.r.t NE1|HY1427|
|Site 2|Site ID w.r.t NE2|HY3213|
|NE ID 1|NE 1 ID/node id|2401:4900:d0:40d4:0:182:0:542|
|Node Name1|NE1 Node Name||
|NE ID 2|NE 2 ID|2401:4900:d0:40d4:0:182:0:543|
|Node Name 2|NE2 Node Name||
|Link Vlan|Vlan ID running over either of one or both node inteface|########|
|IF Board 1|link Board name of NE1|mmwRFModule|
|IF Board 2|link Board name of NE2|mmwRFModule|

|ODU 1|ODU Board name for NE1|RFU-C||
|ODU 2|ODU Board name for NE2|RFU-C||
|Link Configuration|Link Configuration value|1+0 (SA-Eband)||
|Ethernet Capacity (Mbps)||182.679||
|Max E1 capacity||||
|FreqChannelTx||71500||
|Modulation||qam-64||
|FreqChannelRx||81500||
|Total Link Capacity (Mbps)||1125.523||
|Channel Spacing||250||
|Highest Modulation Node 1||qam-64||
|Highest Modulation Node 2||qam-64||
|NE1 Cabinet Index||||
|NE1 Shelf Index|||**Commented [AB2]:**Need to Add Cabinet & slot index|
|NE1 Slot||0||
|NE1 Port||1||
|NE2 Cabinet Index||1||
|NE2 Shelf index||1||
|NE2 Slot||0||
|NE2 Port||1||
|Bandwidth||1125.523||
|Lowest-Order AM for Node 1||qpsk||
|Lowest-Order AM for Node 2||qpsk||
|Node1 Max Tx Power(24- Hour)|Node1 Max Tx Power(24-Hour) From NMS parsing|||
|Node2 Max Tx Power(24- Hour)|Node1 Max Tx Power(24-Hour) From NMS parsing report|||

|Node1 Min Tx Power(24- Hour)|From NMS parsing report|
|---|---|
|Node2 Min Tx Power(24- Hour)|From NMS parsing report|
|Node1 Max Rx Level(24-Hour)|From NMS parsing report|
|Node2 Max Rx Level(24-Hour)|From NMS parsing report|
|Node1 Min Rx Level(24-Hour)|From NMS parsing report|
|Node2 Min Rx Level(24-Hour)|From NMS parsing report|
|Node1 ATPC Status|From NMS parsing report|
|Node2 ATPC Status|From NMS parsing report|
|Node1 Max ACM|From NMS parsing report|
|Node2 Max ACM|From NMS parsing report|
|Node1 Min ACM|From NMS parsing report|
|Node2 Min ACM|From NMS parsing report|
|Aggregate node 1 for site A|From NMS parsing report|
|Aggregate node 2 for site B|From NMS parsing report|
|D-XPIC TX Frequency|From NMS parsing report|
|D-XPIC RX Frequency|From NMS parsing report|
|VLAN1|From NMS parsing report|
|VLAN2|From NMS parsing report|
|EMS1/NMS IP1|From NMS parsing report|
|ENM1/NMS1 NAME|From NMS parsing report|

|EMS2/NMS IP2|From NMS parsing report|
|---|---|---|
|EMS2/NMS2 Name|From NMS parsing report||
|FreqBand|Site A Tx Freq [MHz] & Site Z Tx Freq [MHz]|23|
|Aggergation Link ID|The Aggregation Link ID create with the combination of following attributes: LinkName_Manufacture_FreqBand if unique value will be different than Value will be seaperated by","|1005_MU- 2064_MU_Ceragon_23,1005_MU- 2064_MU_Ceragon_15|
|Aggregation Link Detail Insert Date|Rest links LinkID that are agreegated in each vendor for unique link Configuration|**10.64.119.101_MU-1-1-1-0-1** **10.64.119.100_MU-1-1-1-0-1,** **10.64.119.102_MU-1-1-0-0-1** **10.64.119.99_MU-1-1-0-0-1,** **10.64.119.102_MU-1-1-1-0-1** **10.64.119.99_MU-1-1-1-0-1,**|

#### 18.2.1.8 Capacity-wise HOP Categorization:_ Purpose

To classify MW / UBR transmission links into clear capacity buckets, enabling:

- Quick network capability assessment

- Planning vs deployment validation

- Identification of low / mid / high capacity HOPs

- Simplified dashboard filtering & analytics

#### Capacity Range Buckets (Standardized)

MW / E-Band Capacity Numeric Range Mapping

Range Logic Used (Mbps):

**Capacity Calculation Criteria:**

Below are capacity calculation as per Hop type , channel spacing & Modulation. For any link any value missing will be consider under unidentified category.

Also for E-BAND SDB hop type capacity will be calculated same as E-Band Hop type with addition of Capacity of link having same link id of E-Band SDB link.

|**LINK** **CONFIGURATION**|**CHANNEL** **SPACING**|**MODULATION**|**Max Capacity**|**range**|
|---|---|---|---|---|
|1+0|56|1024QAM|~700|**501 – 1000**|
|1+0|28|2048 QAM|~250|0-250|
|1+0|56|128 QAM|~350|251-500|
|2+0 XPIC|56|2048QAM|~1200|**1001 – 2000**|
|1+0|28|2048QAM|~350|251-500|
|1+0|56|2048QAM|~700|**501 – 1000**|
|2+0 XPIC|28|2048QAM|~700|**501 – 1000**|
|1+0|28||~350|251-500|
|2+0 XPIC|56|512 QAM|~850|**501 – 1000**|
|2+0 XPIC|28||~700|**501 – 1000**|
|1+0|56|512 QAM|~530|**501 – 1000**|
|1+0|28|128 QAM|~250|0-250|
|2+0 XPIC|56||~1000|**501 – 1000**|
|1+0|56| 102|4 ~700|**501 – 1000**|
|1+0|56||~700|**501 – 1000**|
|1+0|28|1024(SFEC)|~270|251-500|
|2+0 XPIC|56|1024(WFEC)|~1000|**1001 – 2000**|
|1+0|56|4 QAM|~120|0-250|
|1+0|56|64 QAM|~350|0-250|
|1+0|56|256 QAM|~430|251-500|
|1+0|28|512 QAM|~250|0-250|
|1+0(EBAND)|250|64 QAM|~700|**501 – 1000**|
|1+0(EBAND)|250|512 QAM|~1200|**1001 – 2000**|
|1+0|28|1024(WFEC)|~250|251-500|
|2+0 XPIC|56|1024(SFEC)|~1000|**1001 – 2000**|
|MIMO|56||~1200|**1001 – 2000**|
|1+0|28|256 QAM|~250|0-250|
|2+0 XPIC|28|1024(WFEC)|~430|251-500|
|1+0(EBAND)|250|4096 QAM|~1800|**1001 – 2000**|
|2+0 XPIC|28|1024(SFEC)|~430|251-500|
|1+0|28|1024 QAM (Light EFC)|~700|**501 – 1000**|
|2+0 XPIC|28|1024 QAM (Light EFC)|~430|251-500|

|4+0 XPIC|56|~2000|**2001 – 4000**|
|---|---|---|---|
|2+0 XPIC|56 4 QAM|~200|**0-250**|
|1+0(EBAND)|250 4 QAM|~60|**0-250**|
|2+0 XPIC|56 256 QAM|~850|**501 – 1000**|
|1+0(EBAND)|250 32 QAM|~430|251-500|
|1+0|281024 QAM (Strong EFC)|~250|251-500|
|2+0 XPIC|28 16 QAM|~350|251-500|
|1+0|561024 QAM (Strong EFC)|~430|251-500|
|2+0 XPIC|28 4 QAM|~120|0-250|
|1+0|28 4 QAM|~60|0-250|
|2+0 XPIC|28 512 QAM|~430|251-500|
|1+0(EBAND)|250 256 QAM|~1000|**1001 – 2000**|
|2+0 XPIC|28 64 QAM|~350|251-500|
|2+0 XPIC|28 128 QAM|~350|251-500|
|1+0|56 32 QAM|~250|0-250|
|MIMO|28 2048 QAM|~1000|**501 – 1000**|
|1+0|28 16 QAM|~120|0-250|
|2+0 XPIC|56 64 QAM|~850|**501 – 1000**|
|1+0|26|~350|0-250|
|1+0|52|~700|**501 – 1000**|
|2+0 XPIC|28 4096 QAM|~700|**501 – 1000**|
|2+0 XPIC|56 4096 QAM|~1200|**1001 – 2000**|
|2+0 XPIC|28 256 QAM|~430|251-500|
|1+0|28 8 QAM|~60|0-250|
|1+0(EBAND)|500 256 QAM|~2000|**2001 – 4000**|
|4+0 XPIC|56 1024(WFEC)|~1000|**1001 – 2000**|
|1+0|28 64 QAM|~120|0-250|
|1+0|28 32 QAM|~120|0-250|
|2+0 XPIC|28 16 QAM|~350|0-250|
|2+0 XPIC|28 64 QAM|~350|0-250|
|1+0(EBAND)|250 2048 QAM|~1800|**1001 – 2000**|
|2+0 XPIC|28 32 QAM|~250|0-250|
|2+0 XPIC|56 128 QAM|~700|**501 – 1000**|
|1+0|26.5|~200|0-250|
|1+0(EBAND)|250 128 QAM|~850|**501 – 1000**|
|2+0 XPIC|28 32 QAM|~250|251-500|
|2+0 XPIC|281024 QAM (Strong EFC)|~430|251-500|

|2+0 XPIC|56|16 QAM|~250|251-500|
|---|---|---|---|---|
|1+0|56|8 QAM|~120|0-250|
|1+0|56|16 QAM|~250|0-250|
|1+0(EBAND)|250|1024 QAM|~1400|**1001 – 2000**|
|4+0 XPIC|56|512 QAM|~850|**1001 – 2000**|
|1+0|28|256 QAM_Weak|~250|0-250|
|4+0 XPIC|56|2048 QAM|~2000|**2001 – 4000**|
|4+0 XPIC|28||~1200|**1001 – 2000**|
|MIMO|28|1024(SFEC)|~1000|**501 – 1000**|
|2+0 XPIC|56|32 QAM|~430|251-500|
|1+0|28|4096 QAM|~350|251-500|
|2+0 XPIC|56|1024 QAM (Light EFC)|~1000|**1001 – 2000**|
|4+0 XPIC|28|2048 QAM|~1200|**1001 – 2000**|
|2+0 XPIC|28|128 QAM|~350|0-250|
|1+0(EBAND)|250||~1200|**1001 – 2000**|
|4+0 XPIC|28|512 QAM|~850|**501 – 1000**|
|MIMO|28||~700|**501 – 1000**|
|1+0|52.5||~350|251-500|

|**MW/UBR Report View:**|
|---|
|ATTRIBUTES|
|LINK ID|
|LINK NAME|
|EQUIPMENT 1 MODEL|
|EQUIPMENT 2 MODEL|
|NODE NAME 1|
|NODE NAME 2|
|VENDOR|
|SITE 1|
|SITE 2|
|NE ID 1|
|NE ID 2|
|NE1 CABINET INDEX|
|NE1 SHELF INDEX|
|NE1 SLOT|

#### For UBR Links:

Below table will be used for UBR links:

|**Channel Spacing ()**||**UL/DL Modulation**|**Link** **Configuration**|**Max Link** **Capacity**|**Capacity** **Range**|
|---|---|---|---|---|---|
||20|QPSK 3/4|1+0|100 Mbps|0–250|
||20|16-QAM 3/4|1+0|100 Mbps|0–250|
||20|64-QAM 2/3|1+0|100 Mbps|0–250|
||20|64-QAM 3/4|1+0|100 Mbps|0–250|
||20|64-QAM 5/6|1+0|100 Mbps|0–250|
||20|256-QAM 3/4|1+0|100 Mbps|0–250|
||20|256-QAM 5/6|1+0|100 Mbps|0–250|

---|---|---|---|
|40|16-QAM 3/4|1+0|200 Mbps|0–250|
|40|QPSK 3/4|1+0|200 Mbps|0–250|
|40|64-QAM 2/3|1+0|200 Mbps|0–250|
|40|64-QAM 3/4|1+0|200 Mbps|0–250|
|40|64-QAM 5/6|1+0|200 Mbps|0–250|
|40|256-QAM 3/4|1+0|200 Mbps|0–250|
|40|256-QAM 5/6|1+0|200 Mbps|0–250|
|80|64-QAM 3/4|1+0|400 Mbps|251–500|
|80|256-QAM 5/6|1+0|400 Mbps|251–500|
|20||1+0|100 Mbps|0–250|
|40||1+0|200 Mbps|0–250|
|80||1+0|400 Mbps|251–500|
|20|2xQPSK 1/2|1+0|200 Mbps|0-250|
|20|2xQPSK 3/4|1+0|200 Mbps|0-250|
|20|2x16-QAM 1/2|1+0|200 Mbps|0-250|

---|---|
|2x16-QAM 3/4 |1+0 ||
|20 ||200 Mbps 0-250 |
|20 2x64-QAM 2/3 |1+0 |200 Mbps 0-250 |
|20 2x64-QAM 3/4 |1+0 |200 Mbps 0-250 |
|20 2x64-QAM 5/6 |1+0 |200 Mbps 0-250 |
|20 2x256-QAM 3/4 |1+0 |200 Mbps 0-250 |
|20 2x256-QAM 5/6 |1+0 |200 Mbps 0-250 |
|40 2xQPSK 1/2 |1+0 |400 251-500 |
|40 2x16-QAM 3/4 |1+0 |400 251-500 |
|40 2x64-QAM 2/3 |1+0 |400 251-500 |
|40 2x64-QAM 3/4 |1+0 |400 251-500 |
|40 2x64-QAM 5/6 |1+0 |400 251-500 |
|40 2x256-QAM 3/4 |1+0 |400 251-500 |
|40 2x256-QAM 5/6 |1+0 |400 251-500 |
|80 2xQPSK 1/2 |1+0 |800 501-1000 |
|80 2x16-QAM 3/4 |1+0 |800 501-1000 |
|80 2x64-QAM 2/3 |1+0 |800 501-1000 |
|80 2x64-QAM 3/4 |1+0 |800 501-1000 |
|80 2x64-QAM 5/6 |1+0 |800 501-1000 |
|80 2x256-QAM 3/4 |1+0 |800 501-1000 |
|80 2x256-QAM 5/6 |1+0 |800 501-1000 |
|20 1x16-QAM 3/4 |1+0 |100 0-250 |
|20 1x64-QAM 3/4 |1+0 |100 0-250 |
|20 1x64-QAM 5/6 |1+0 |100 0-250 |
|20 1x256-QAM 3/4 |1+0 |100 0-250 |
|20 1x256-QAM 5/6 |1+0 |100 0-250 |
|40 1x16-QAM 3/4 |1+0 |200 0-250 |
|40 1x64-QAM 3/4 |1+0 |200 0-250 |
|40 1x64-QAM 5/6 |1+0 |200 0-250 |
|40 1x256-QAM 3/4 |1+0 |200 0-250 |
|40 1x256-QAM 5/6 |1+0 |200 0-250 |
|80 1x16-QAM 3/4 |1+0 |400 251-500 |
|80 1x64-QAM 3/4 |1+0 |400 251-500 |
|80 1x64-QAM 5/6 |1+0 |400 251-500 |
|80 1x256-QAM 3/4 |1+0 |400 251-500 |
|80 1x256-QAM 5/6 |1+0 |400 251-500 |
|   **Highest Modulation Calculation order:** **Order** **Modulation**  | | |
|1 BPSK 1/2 |||
|2 QPSK 1/2 |||
| |Page 151 of 1|87|

|3|QPSK 3/4|
|4|2xQPSK 1/2|
|5|2xQPSK 3/4|
|6|16-QAM 1/2|
|7|2x16-QAM 1/2|
|8|16-QAM 3/4|
|9|1x16-QAM 3/4|
|10|2x16-QAM 3/4|
|11|64-QAM 2/3|
|12|2x64-QAM 2/3|
|13|64-QAM 3/4|
|14|1x64-QAM 3/4|
|15|2x64-QAM 3/4|
|16|64-QAM 5/6|
|17|1x64-QAM 5/6|
|18|2x64-QAM 5/6|
|19|256-QAM 3/4|
|20|1x256-QAM 3/4|
|21|2x256-QAM 3/4|
|22|256-QAM 5/6|
|23|1x256-QAM 5/6|
|24|2x256-QAM 5/6|

#### UBR Report View

|**Main Attributes**|**UBR values attributes**|
|---|---|
|LINK ID|TRANSMISSION LINK ID|
|LINK NAME|LINK NAME|
|EQUIPMENT 1 MODEL|NODE 1 TYPE|
|EQUIPMENT 2 MODEL|NODE 2 TYPE|
|NODE NAME 1|NODE 1 NAME|
|NODE NAME 2|NODE 2 NAME|
|VENDOR|MANUFACTURER|
|SITE 1|SITE 1|
|SITE 2|SITE 2|
|NE ID 1|NODE 1 ID|

|NE ID 2|NODE 2 ID|
|---|---|
|NE1 CABINET INDEX|NODE 1 CABINET INDEX|
|NE1 SHELF INDEX|NODE 1 SHELF INDEX|
|NE1 SLOT|NODE 1 SLOT INDEX|
|NE 1 INDEX ON SLOT|NODE 1 INDEX ON SLOT|
|NE1 PORT|NODE 1 PORT INDEX|
|IF BOARD 1|NODE 1 BOARD|
|NE2 CABINET INDEX|NODE 2 CABINET INDEX|
|NE2 SHELF INDEX|NODE 2 SHELF INDEX|
|NE2 SLOT|NODE 2 SLOT INDEX|
|NE 2 INDEX ON SLOT|NODE 2 INDEX ON SLOT|
|NE2 PORT|NODE 2 PORT INDEX|
|IF BOARD2|NODE 2 BOARD|
|Channel Spacing|CHANNEL SPACING|
|HOP TYPE|LINK CONFIGURATION|
|Frequency Band||
|Modulation|MODULATION in MW & Max modulation value from UL/DL MODULATION IN UBR|
|CALCULATIVE MAX CAPCITY||
|CAPACITY RANGE||

#### 18.2.1.9 Node Management IPversion:

To provide clear visibility of node management IP discovery and classify nodes based on IP address version (IPv4 / IPv6 / Dual-Stack).

This helps customers assess network readiness, standardization, and future IPv6 migration status.

**IP Version Distribution (Primary Visual) Chart Type:** Donut / Pie Chart **Segments:**

- IPv4

- IPv6

- Dual-Stack

- Missing IP

#### Report View:

|**Attributes**|**Sample Value**|**Input Value**|
|---|---|---|
|CIRCLE|MH|From IP data|
|NODE ID|2401:4900:84:44f4:0:cb7:1600:5e_MH|From IP data|
|NODE NAME|PUN3635|From IP data|

|IP ADDRESS|2401:4900:84:44f4:0:cb7:1600:5e|From IP data|
|---|---|---|
|VLAN||From IP data|
|PLANE TYPE||From IP data|
|IP TYPE|IPv6|From IP data|
|GATEWAY IP||From IP data|
|SUBNET||From IP data|
|SITE ID|PUN3635_MH|From IP data|
|SUPPORTED TECHNOLOGY|DCN|From IP data|
|NODE TYPE|IP-20C|From IP data|
|MANUFACTURER|Ceragon|From IP data|
|EMS/NMS IP|10.55.88.135|From IP data|
|EMS/NMS NAME|Ceragon_Netmaster_MH1|From IP data|
|CREATED DATE|18-02-2026 10:18|From IP data|
|LAST UPDATED|18-02-2026 10:18|From IP data|
|LATITUDE|18.4356149|From IP data|
|LONGITUDE|73.9144708|From IP data|

#### 18.2.1.10 Planned Vs Configured

This will help user to analyse sync of Planning with NMS deployment & running configuration.

#### 1. Top KPI Tiles (High-Level Validation)

|**KPI**|**Description**|
|---|---|
|**Total Planned Links**|Links planned in MIDS|
|**Deployed & Matched Links**|Links found in NMS and fully matching plan|
|**Planned but Not Deployed**|Links missingin NMS|
|**Deployed but Not Planned**|Extra links in NMS not present in MIDS|
|**Config Mismatch Links**|Links with parameter deviation|
|**Deployment Compliance %**|(Matched ÷ Planned)× 100|

#### Report View:

|**CIRCLE**|**MH**|
|---|---|
|Planned Link Plan Id|MW-N-MAH-01022024-1739|
|Planned HOP ID|INJ5133-MA1126|
|Planned HOP Site A|INJ5133|
|Planned HOP Site B|MA1126|
|Planned HOP Manufacturer|CERAGON|
|Planned HOP Type|1+0|
|Planned HOP MW Chassis Site A|IP-20C|
|Planned HOP MW Chassis Site B|IP-20C|
|Planned HOP TX Frequency|18112.5|
|Planned HOP RX Frequency|19122.5|
|Planned HOP NMS STATUS|Matched|

---|
|Matched Details|Hop type mismatch|
|Planned HOP Site A Latitude|18.9378|
|Planned HOP Site A Longitude|76.49029|
|Planned HOP Site B Latitude|18.9105|
|Planned HOP Site B Longitude|76.4671|
|Matched NMS HOP ID|2401:4900:84:44f4:0:1c8:0:4c_MH-1-1-1-0- 1_2401:4900:84:44f4:0:1c8:0:4b_MH-1-1-1-0-1|
|Matched NMS HOP Name|INJ5133_MH-MA1126_MH|
|Planned vs Configured HOP Site A Node Model|IP-20C|
|Planned vs Configured HOP Site B Node Model|IP-20C|
|Configured HOP Site A Node Model|IP-20C|
|Configured HOP Site B Node Model|IP-20C|
|Configured HOP TX Frequency|18112.5|
|Configured HOP RX Frequency|19122.5|
|Configured HOP Channel Spacing|28|
|Configured HOP Type|1+0|
|Configured HOP Modulation|64QAM|

#### 2. Planning vs Deployment Status Distribution

**Chart Type:** Stacked Bar / Donut

**Categories:**

- Planned & Deployed (Match)

- Planned but Not Deployed

- Deployed but Not Planned

- Deployed with Mismatch

**3. Configuration Match Validation (Core Audit View) Validated Parameters For MW**

   - Frequency

   - Channel Spacing

- Modulation (ACM Max)

- Link Configuration/HOP Type (1+0 / 2+0 / 4+0 / SDB)

#### Validated Parameters For UBR

- Channel Spacing

- Link Configuration/HOP Type (1+0 )

#### Chart Type: Heatmap / Table

|**Parameter**|**Match %**|**Mismatch %**|
|---|---|---|
|Frequency|92%|8%|
|Channel Spacing|95%|5%|
|Modulation|88%|12%|
|Capacity|85%|15%|

#### Capacity Deviation View (Planning vs Deployed)

Under This Section Planning Capacity is calulated on basis of below attributes & capacity will be calculated as per table mention under Capacity wise HOP Categorization.

#### MW Link capacity calculation Rule:

Planning attribute which will be fetched from MIDS w.r.t latest HOP. HOP IP HOP Type Bandwidth Modulation

ACM MAX

Capacity calculation rule will be as below for Planned links & NMS Links where Total Link capacity is Blank: Capacity = (Spectial Efficiency(w.r.t Modulation matched) * Efficiency Factor(K) *Channel Spacing) * No. Of Channel

Where Spectial Efficency calculate as below table value of Modulation:

|**Modulation**|**Modulation** **Order (M)**|**Spectral** **Efficiency** **(bps/Hz)**|
|---|---|---|
|BPSK|2|1|
|QPSK|4|2|
|8QAM|8|3|
|16QAM|16|4|
|32QAM|32|5|
|64QAM|64|6|
|128QAM|128|7|
|256QAM|256|8|
|512QAM|512|9|
|1024QAM|1024|10|
|2048QAM|2048|11|

|4096QAM|4096 12|
|**Efficiency Factor(** **For HOP where Fr** If Manufacturer = C Else value will be K|**K)** **equency Band is any value except 80 Ghz** eragon then K= 0.85, =0.80|
|**For HOP Where F**|**requency Band value is 80 Ghz vendor specific value will be considered**|
|**Vendor / E-Band** **Type**|**Efficiency Factor (K)** **range** **Efficiency** **Factor (K)** **Value**|
|Ceragon E-Band|**0.88 – 0.95** 0.92|
|Nokia E-Band|**0.87 – 0.94** 0.91|
|Huawei E-Band|**0.85 – 0.92** 0.88|
|Aviat EBand|0.90|

No. Of Channel Calculation: Match

|**HOP Type**|**No. of Channels**|
|---|---|
|1+0|1|
|1+1|1|
|1+0(XPIC)|2|
|1+0 DC|1|
|1+1 DC|1|
|2+0|2|
|XPIC|2|
|4+0|4|
|Eband|1|
|MIMO|4|
|D-XPIC|4|
|D-XPIC DC|4|
|2+0 XPIC|2|
|1+0(EBAND)|1|
|4+0 XPIC|4|
|SOFT DC|1|
|XPIC+DC|2|
|HARD UPGRADE XPIC|2|
|E-BAND SDB|1|

|E-BAND SDB(NEW)|1|
|---|---|
|SOFT XPIC|2|
|E BAND|1|
|E-BAND SDB(EXISTING)|1|
|D-XPIC+DC|4|

#### Example :

For Frequency band=80 Special Efficiency = 7 as Modulation value =128QAM . Channel Spacing =250 Manufacturer = Ceragon HOP Type = 1+0(EBAND) **Capacity** = 7 * 250* 0.92 * 1= 1610 Mbps Can match as 1510 to 1710 value.

For Frequency band=15 Special Efficiency = 7 as Modulation value =128QAM . Channel Spacing = 56 Manufacturer = Ceragon HOP Type = 1+0(XPIC)

**Capacity** = 7 * 56* 0.85 * 2= 666.4 Mbps Can match same HOP as 550 to 750 value.

#### From NMS MW link Match value of Total Link Capacity on basis of Below rule:

1. Take value of HOP Total link Capacity

2. If Total link Capacity value is Blank than use Capacity calculation rule.

3. If Capacity Calculation Rule Mandatory fields not available than mark as Unidentified HOPs.

#### For UBR LINKS Capacity Rules:

Planning attribute which will be fetched from MIDS w.r.t latest HOP. HOP ID Bandwidth Modulation ACM MAX

Capacity calculation rule will be as below for Planned links & NMS Links where Total Link capacity is Blank: Capacity = (Spectial Efficiency(w.r.t Modulation matched) * Efficiency Factor(K) *Channel Spacing) * No. Of Channel

#### Once Planning capacity calculated it will show a comparison HOP Count as Number of Links

|**KPI**|**Description**|
|---|---|
|**Total Planned Matched Links**|Planned links Matched with NMS links|
|**Capacity Non-Matched links**|Planned HOPS where Planned capacity is > NMS Total Link Capacity|
|**Capacity Matched links**|Planned HOPS count where Planned HOP Capacity <=Total link Capacity of HOP|

**Compliance %** (Matched ÷ Planned) × 100

- **Chart Type:** Bar / Scatter • **Y-Axis:** Link ID Count

   - **X-Axis(CIrcle wise):** Capacity Matched/Non Matched

   - **Bars:** Capacity Matched/Non Matched

#### Report View:

#### Link ID Circle Site A Site B Planned Status Deployed Status Deviation Type Severity

Click from any chart → opens this table.

#### 7. Smart Validation Rules (Backend Logic)

|**Condition**|**Status**|
|---|---|
|Planned link found in NMS & all params match|Valid|
|Planned link missingin NMS|Not Deployed|
|Deployed link missingin MIDS|Unplanned|
|Any parameter mismatch|Mismatch|

#### Filters

- HOP Type (C-Band / E-Band / SDB)

- Capacity Range

### 18.2.2 AI Inference on RAN/MW Data:

This Section is to be used to Showcase AI role on Prediction of

- a. RAN Node

- b. MW Capacity Utilization on basis of Historical trend.

- c. Capacity Requirement on basis of RAN Node/Cell dependency.

### 18.2.3 Audit Insight:

**Missing Txn Links** : No. of Planned links Non matched with NMS Discovery HOP. **Non-Matched Freq. HOP** : No. Of links Matched with Planned links but Frequency non matched. **Non-Matched Channel BW. HOP** : No. Of links Matched with Planned links but Channel Spacing non matched. **Orphan Node:** Count of Node categories as Orphan node . **Orphan Txn Links:** Count of Node categories as Orphan links. **Duplicate Node:** Count of Node categories under Duplicate Node. **Orphan RAN Sites** : Count of RAN Sites where No Media Nodes as MW/UBR/FTTH/POP etc. Identified.

**Summary Dashboard:**

---|---|---|---|
|**Validation Area** e|**Total Checks** |**Passed** |**Failed**  |**Pass %**  e|
|Node / Class / Attribute Count |250 |240 |10  |96%  |
|Duplicate Data|120|110|10|92%|
|MissingClasses / Attributes|150|140|10|93%|
|Nomenclature Validation|100|95|5|95%|
|Hardware & Cabinet Information|80|78|2|97%|
|Site ID Mapping|90|85|5|94%|
|GPS Validation|70|65|5|93%|
|Cell-to-RU Mapping|60|55|5|92%|

## 18.3 Dashboard Computation & Implementation

Dashboards are computed from the freshly loaded inventory and the latest audit results for the active circle / vendor and domain context. Discovery counts, the NMS health gauge, distribution charts, IP-audit gauges and the top anomaly insights are aggregated per circle and per domain at view time, and recomputed on refresh.

_Figure: RAN dashboard — discovery KPIs, health, anomalies and distributions (live tool)._

The same canvas re-paints for each domain via the RAN / Txn toggle and Type selector, as shown for Microwave below.

_Figure: Microwave dashboard — domain-specific discovery and link analytics (live tool)._

## 18.4 Service Stitching Dashboard & Data Quality KPIs

The following KPIs are computed per circle per sync cycle and published as the Service Stitching dashboard. They track inventory completeness and stitching coverage over time.

### 18.4.1 Data Quality KPIs

|**KPI Name**|**Formula**|**Target**|**Alert Threshold**|
|---|---|---|---|
|**Stitching Coverage %**|(STITCHED services) ÷ (Total RAN IPs) × 100|≥ 85%|< 70%|
|**TX Discovery Rate**|(Services with confirmed TX)÷ Total × 100|≥ 90%|< 75%|
|**VLAN Match Rate**|(Services with ≥ 70% match) ÷ Total × 100|≥ 95%|< 85%|
|**L2 Resolution Rate**|(Services with L2 confirmed)÷ Total × 100|≥ 88%|< 75%|
|**Cloud Connection Rate**|(Services using IP Cloud) ÷ Total × 100|≤ 10%|> 25%|
|**Free Inventory Detected**|Count of MW nodes with IF frequency and no link|Track weekly trend|> 5% of MW nodes|
|**Audit Flag Resolution** **Rate**|Flags cleared ÷ flags raised (30-day) × 100|≥ 80%|< 60%|
|**Average Confidence** **Score**|Sum(scores) ÷ Total services|≥ 78|< 65|

### 18.4.2 Dashboard Widgets

- **Stitching status distribution** — Stitched / Partial / Suggested / Unresolved / Unstitched counts and % per circle, technology (4G / 5G) and plane.

- **Confidence score profile** — average score and score-band distribution; trend per sync cycle.

- **Transmission media mix** — services by parent media (direct Wireline, MW, UBR, FTTH, proximity, AIinferred).

- **AI Audit flags** — open flags by type (VLAN_MISMATCH, NO_TX_NODE, MISSING_TX_HOP, MISSING_AGW, MISSING_CORE, FREE_INVENTORY_FOUND) with 30-day resolution rate.

- **AI suggestions** — links suggested by Condition 1–4 with remark and confidence, for accept / reject.

- **Cloud dependency** — L2 → AGW and AGW → Core segments represented as IP Cloud.

- **Drill-down** — circle → site → service → hop view, linked to the E2E Stitching Report, Topology / Service Path view and Map view.

### 18.4.3 Service Stitching User Interface

The stitching logic and reports of this document are presented on the Service Path Explorer Canvas (User Manual v3.5 §4.2, §5.2-§5.3) as follows.

|**UI element**|**Content**|**Source in this design**|
|---|---|---|
|**KPI strip**|Total Sites, Fully Stitched, Partial, Unresolved, Suggested, Stitch %|Status bands of the confidence score|
|**Map View**|Circle pins and clustered sites by state; chain hops coloured MW / UBR / Fiber / L2-L3; Nodes / Stitched / SVC counters|Stitching output with site coordinates|
||Inventory stream: RAN (eNodeB, gNodeB, SRAN),||
|**Map View Details**|Transport (MW, UBR, Fiber), Core (Control / User plane, Abis)|Input data sources|
||Technology badge, PATH / AUDIT, Service Instance||
|**Service panel**|Identifier, State, Confidence (% match), Technical Intelligence|Service key, status, score|
|**Animated Service Path** **View**|RAN → Transport → Access → Aggregation → Core lanes; INTERNAL, L2 CIRCUIT, L3 CIRCUIT labels; AI INFERRED badges; Default_AGW; MISSING_CORE|Hop sequence, TXN Link ID, audit flags|
|**Report tab**|Service StitchingReport and AI audit report|Output report schema|

_Figure: Service Path Explorer - stitching KPI strip and Map View (User Manual v3.5 Figure 78)._

## 18.5 AI Intelligence (BETA) - AI/ML Audit Dashboards

AI Intelligence groups NETIQ's machine-learning audits under the Network Intelligence View (User Manual v3.5 §4.1.6). Each dashboard pairs a deterministic audit rule with an AI/ML prediction or suggestion, keeps discovered values separate from inferred ones, and exposes every result as a drillable, export able report. The module is in

BETA: suggestions are surfaced for review and are not written back to the inventory without acceptance.

|**#**|**Dashboard**|**Domain**|**Audit basis**|**AI/ML element**|**User** **Manual v3.5**|
|**4**|Duplicate Node & Cell Resolution|RAN|Duplicate Detector|Correct-record prediction|§4.1.6.4|
|**5**|Baseline Parameter Audit|RAN|Parameter baseline|Deviation ranking|§4.1.6.5|
|**6**|Cell-to-RU Mapping Suggestion|RAN|Cell-to-RU Link Audit|RRU model suggestion (multi- report frequency)|§4.1.6.6|
|**7**|5G Upgrade Readiness|RAN|Technology / hardware inventory|Upgrade-path classification|§4.1.6.7|
|**8**|GPS Suggestion|RAN / Txn|GPS Accuracy Audit|Coordinate imputation from other reports|§4.1.6.8|

### 18.5.1 Degraded Link Audit

**Purpose.** Classify every MW / UBR hop by health so that degraded and at-risk links are found before they cause outages.

**Inputs.** MW Link Report and UBR Link Report (link status, operational state), Transmission Node Report; previous-cycle link states for trend.

**Processing logic**

1. Read the status signals of every active hop from the latest link inventory.

2. Map each hop to a signal class: Strong Signal, Nodes In Range, Holding Status, Improving Signal, Recovering States, Holding Steady or Critical Down Signal, comparing with the previous cycle to detect improvement or recovery.

3. Roll the signal classes up into a health class: Healthy, At Risk or Degraded.

4. Publish the health mix (share of healthy hops) and the count and share of each signal class.

|**Dashboard element**|**Metric / content**|
|---|---|
|**Link Health Status Mix**|Healthy / At Risk / Degraded share of all hops; healthy % in the centre|
|**Status & Prediction Signals**|Count and % of active linksper signal class;total classified signal states|
|**Operational links %**|Healthy hops ÷ total hops × 100|

**Report fields (drill-down / export).** Link ID, Site A / Site B, NE IDs, vendor, signal class, health class, previous class, circle.

_Figure: Degraded Link Audit (User Manual v3.5 §4.1.6.1, live tool)._

**Purpose.** Validate live MW / UBR link configuration against the planned design and classify every deviation. **Inputs.** Planned vs Configured Link Report (MIDS plan), MW Link Report, UBR Link Report.

#### Processing logic

1. Match planned and configured links on the composite key (HOP ID + manufacturer vs Link ID Site A-Site B either order + manufacturer).

2. For matched links compare Frequency, Channel Spacing, Modulation and HOP Type.

3. Classify each link into one deviation category - Missing Link, Unplanned Link (Likely New / Partial / Match Gap), Modulation Deviation, Frequency Deviation, Channel Spacing Deviation, combinations, or Out of Scope (vendor not in live report).

4. Rank the categories; show the top 10 and group the remainder as Other. **Dashboard element Metric / content** SS

**Validation Outcome** Total compared links split into validated and deviating **Deviation Breakdown** Link count per deviation category (top 10 + Other)

**Report fields (drill-down / export).** Planned HOP ID, Link ID, Site A / Site B, planned vs configured frequency, channel spacing, modulation, HOP type, deviation category.

(

_Figure: Frequency Deviation - Planned vs Configured (User Manual v3.5 §4.1.6.2, live tool)._

### 18.5.3 Missing Parameter Prediction (RAN)

**Purpose.** Detect RAN records with missing mandatory attributes and predict the most probable value.

**Inputs.** RAN Node, Cell (2G / 4G / 5G) and Hardware reports; RAN IP Report; Site Report.

**Processing logic**

1. Run the Missing Field Detector rules to find missing mandatory attributes (EARFCN, MCC / MNC, TAC, latitude / longitude, cabinet product name, ...).

2. For each gap, derive candidate values from related records - sibling cells of the same node, the same site, the same band - and from other source reports.

3. Select the most probable value and attach a confidence and the evidence used.

4. Group predictions by attribute set and by type (2G, 4G, 5G, HW).

**Dashboard element Metric / content** a **Prediction Type** All / 2G / 4G / 5G / HW predictions Count of predicted records per attribute set (e.g. earfcn; mcc, mnc; **Prediction Insights** cabinet_product_name; latitude, longitude)

**Report fields (drill-down / export).** Circle, node / cell ID, missing attribute(s), predicted value, confidence, evidence source.

_Figure: Missing Parameter Prediction (RAN) (User Manual v3.5 §4.1.6.3, live tool)._

### 18.5.4 Duplicate Node & Cell Resolution

**Purpose.** Resolve duplicate Node IDs and Cell Names by predicting the correct record in each duplicate group. **Inputs.** Duplicate Node Audit and 2G / 4G / 5G Duplicate Cell Audits; RAN Node and Cell reports; NMS / EMS of each record.

#### Processing logic

1. Form duplicate groups on the duplicate key (Node ID; Cell Name).

2. Score each member on evidence: presence in the latest dump, NMS ownership, site consistency, cell-tonode mapping and naming rules.

3. Classify each group: Correct ID / Cell Identified, Having Issue, Removed (stale member) or Manual Validation Required.

4. Count records whose correct identifier was predicted (Correct Records).

**Report fields (drill-down / export).** Duplicate key, member records, NMS, resolution class, predicted correct identifier, reason.

_Figure: Duplicate Node & Cell Resolution (User Manual v3.5 §4.1.6.4, live tool)._

### 18.5.5 Baseline Parameter Audit

**Purpose.** Find cells whose radio parameters deviate from the approved baseline.

**Inputs.** RAN Cell reports; parameter baseline (Reporting and Attribute Details workbook).

**Processing logic**

1. Select the baseline for each cell by technology, band and vendor.

2. Compare configured values (Bandwidth DL / UL, EARFCN DL / UL, ...) with the baseline.

3. Count deviations per parameter and list the deviating cells.

**Report fields (drill-down / export).** Circle, cell ID, node, parameter, configured value, baseline value.

_Figure: Baseline Parameter Audit (User Manual v3.5 §4.1.6.5, live tool)._

### 18.5.6 Cell-to-RU Mapping Suggestion

**Purpose.** Complete missing cell-to-radio-unit mapping by suggesting the most likely RRU model.

**Inputs.** Cell-to-RU Link Audit; RAN Hardware Report; cell and node reports from several cycles.

1. Audit cells for a mapped radio unit; count Hardware Mapped and Missing HW.

2. For cells without hardware, learn the RRU models used by comparable cells (same node, band, vendor) across reports ("model learning: multi-report frequency").

3. Suggest the most frequent model with a High or Low confidence class.

4. Rank the suggested RRU types.

**Report fields (drill-down / export).** Cell ID, node, band, mapped RU (if any), suggested RRU model, confidence class.

_Figure: Cell-to-RU Mapping Suggestion (User Manual v3.5 §4.1.6.6, live tool)._

### 18.5.7 5G Upgrade Readiness (Technology Upgrade Suggestion)

**Purpose.** Identify sites without 5G and classify how each can be upgraded.

**Inputs.** RAN Node and Cell reports (technology per site), RAN Hardware and Cabinet reports, Ghost Nodes, Site Report.

#### Processing logic

1. Classify every site: 5G Active - No Upgrade Needed, 5G Not Available (target), Ghost Node, Site No Longer Present, Unknown Hardware.

2. For target sites, check installed hardware against 5G compatibility.

3. Classify the upgrade path: Ready to Upgrade to 5G, HW Available / Compatible (SW Upgrade), HW Not Available / Compatible (HW Swap), Partial Upgrade Possible, Unknown Hardware. **Dashboard element Metric / content** a **5G Not Available Status Overview** Share of sites per status; % of sites where 5G is not available

#### Dashboard element Metric / content eel

**5G Upgrade Readiness Breakdown** Count and % of target sites per upgrade path **Report fields (drill-down / export).** Circle, site ID, current technologies, hardware model, readiness class, upgrade path. ee we oe -—@

**Report fields (drill-down / export).** Circle, site ID, current technologies, hardware model, readiness class, upgrade path.

_Figure: 5G Upgrade Readiness (Technology Upgrade Suggestion) (User Manual v3.5 §4.1.6.7, live tool)._

### 18.5.8 GPS Suggestion

**Purpose.** Impute missing or invalid site coordinates from other source reports.

**Inputs.** RAN Site Report, 2G / 4G / 5G Cell Reports, Transmission Site Report, Planned vs Configured Link Report.

#### Processing logic

1. Find sites with missing or invalid latitude / longitude (GPS Accuracy Audit).

2. Search the other source reports, in order, for the same site and take valid coordinates.

3. Record the source report of each suggestion; sites with no source are GPS Not Identified.

4. Summarise by technology and by circle with a success rate.

**Report fields (drill-down / export).** Circle, site ID, technology, suggested latitude / longitude, source report.

### 18.5.9 Governance of AI Suggestions

|**Rule**|**Description**|
|---|---|
|**Separation**|Discovered and inferred values are stored and displayed separately; reports show which is which.|
|**Confidence**|Every suggestion carries a confidence(score or High / Low class)and the evidence used.|
|**Acceptance**|Suggestions are reviewed in the dashboard drill-down; only accepted values are written back, with source tagging.|
|**Manual validation**|Results the model cannot resolve (e.g. Manual Validation Required) are routed to the owning team.|
|**BETA status**|Counts and models are validated against field data before AI Intelligence moves to general availability.|

## 18.6 Node & Cell Change Tracking

For every RAN element type (BTS, gNodeB, eNodeB, Ghost, SRANBS) and for 2G cells, NETIQ compares the latest cycle with the previous one and classifies each record as **Technology change** , **ID change** , **Name change** or **Stable** (User Manual v3.5 §4.1.1.9). A record can fall into more than one change class. Ghost nodes have no technology change; their ID / Name changes are in the change report.

|**Metric**|**Definition**|
|---|---|
|**Total Nodes / Total Cells**|Records of the element type in the latest cycle|
|**Changed vsprev**|Records with at least one change class since the previous cycle|
|**Technology / ID / Name change**|Records whose technology, Node ID (Cell ID) or name changed for the same physical element, matched on site and hardware identity|
|**Stable**|Records with no change|

**Report fields.** Circle, element type, previous and current Node ID, name and technology, site ID, change class(es), cycle timestamp.

## 18.7 Smart Filter (AI Search) - Prompt-to-Report Mapping

The Catchy Search palette, labelled **Smart Filter (BETA) - Powered by AI** in the current build, maps plainlanguage prompts to pre-filtered reports (User Manual v3.5 §3.5). The prompt set is context-aware: the dashboards show data-quality prompts and the Service Path Explorer shows stitching prompts (User Manual v3.5 §3.5.5).

|**Prompt**|**Report / filter opened**|**Context**|
|---|---|---|
|**This link is feeling weak**|Degraded Link Audit / MW link status|Dashboards|
|**Lost? multiple sites forgot where they** **are**|GPS Accuracy Audit / GPS Suggestion|Dashboards|
|**Two nodes, same name. Confusing,** **right?**|Duplicate Node Audit / Duplicate Resolution|Dashboards|
|**Yourplan and reality disagree**|Planned vs Configured / FrequencyDeviation|Dashboards|
|**These cells forgot their frequency**|Missing EARFCN (Missing Field / Prediction)|Dashboards|
|**A node that won't leave**|Ghost Nodes report|Dashboards|
|**Unplugged? Cells without a radio unit**|Cell-to-RU Link Audit / Mapping Suggestion|Dashboards|
|**This name doesn't follow the rules**|Nomenclature Validation|Dashboards|
|**Where is the edge VLAN mismatch?**|Services with VLAN_MISMATCH / MISSING_TX_HOP|Stitching|
|**Edge routing discrepancy on L2/L3** **hops**|Services with MISSING_AGW or Default_AP / Default_AGW|Stitching|
|**Stitching paths with confidence < 80%**|Services with score < 80 (Partial, Suggested, Unresolved)|Stitching|
|**AI Inference: recommended topology** **fixes**|AI audit suggestions (Conditions 1-4)|Stitching|
|**Unresolved edges (missing transport** **nodes)**|Services with NO_TX_NODE|Stitching|
|**Fully stitched active paths (E2E** **verified)**|Services with score ≥ 80|Stitching|

# 19 KPIs & Acceptance Criteria

The following Key Performance Indicators (KPIs) and acceptance thresholds have been defined to validate the successful delivery of the NETIQ platform:

|**KPI**|**Acceptance Threshold**|
|---|---|
|Parser accuracy (field-level)|≥99%per vendor/technology|
|Audit detection rate — High severity (seeded)|100%|
|Audit detection rate — Medium severity (seeded)|≥98%|
|Report completeness|All mandatory columns populated(Node/Cell/HW schemas)|

# 20 Test Cases

This section provides the test cases for NETIQ RAN and MW validation, organized by testing level. Site, Node, and Cell data distribution is based on MCC/MNC values — if any OSS dump contains MCC/MNC values matching different circles, the corresponding cells, nodes, and sites are routed to the appropriate circle per the static reference sheet.

## 20.1 PAN India Level Validation

PAN India level testing validates that element counts aggregate correctly from Circle level to PAN India level. The following test cases apply:

#### PAN-01 — PAN India Inventory Count Validation:

- Load CM dumps for all Circles (Nationwide).

- Aggregate NMS, Site ID, Node ID, and Cell ID counts per the Ericsson and Nokia Attributes and Mapping documents.

- Validate against baseline or previous day's data at NMS level.

- Cross-check Vendor split (Ericsson/Nokia) and Technology split (eNodeB/gNodeB/SRANBs).

- Expected Result: PAN India totals = sum of Circle totals. Pass Criteria: 100% match.

## 20.2 Circle Level Validation

Circle-level validation ensures that each Circle's inventory counts are internally consistent and aggregate correctly to PAN India totals. Vendor distribution and Technology splits are verified per Circle.

## 20.3 Site-Level Validation

Site-level test cases validate Site ID generation, Node and Cell linkage, GPS completeness, and Site-to-Node mapping consistency. Key tests include:

- SITE-01: Validate Site Count (PAN India & Circle). Expected: PAN India site total = sum of Circle site totals.

- SITE-02: Validate Node Presence per Site. Expected: No orphan sites (sites with zero nodes).

- SITE-03: Validate Cell Presence per Site. Expected: No sites without at least one cell.

- SITE-04: GPS Completeness per Site. Expected: All sites must have valid latitude and longitude.

- SITE-05: Site-to-Node Mapping Validation. Expected: Site ID from Node must match Site ID from Cell.

## 20.4 Node-Availability Validation

Node availability testing validates the completeness of node discovery and the accuracy of Node-to-Cell mapping. Technology-wise node counts (eNodeB, gNodeB, SRANBs) are verified.

## 20.5 Cell-Availability Validation

Cell availability testing validates cell discovery completeness across 4G and 5G technologies, including identification of new, disappeared, and updated cell records. CGI construction is also verified.

## 20.6 Duplicate Data Validation

Duplicate validation test cases (VAL-06 to VAL-11) cover Node Name, Node ID, Cell Name, Cell ID, IP Address, and VLAN duplication detection. For each entity type, uniqueness checks are applied per circle scope, and all duplicates are flagged in the audit report.

## 20.7 Missing Attributes & Classes Validation

VAL-12 and VAL-13 validate mandatory class and attribute completeness across nodes and cells. Missing values are flagged against node/cell IDs and class names for corrective action.

## 20.8 Hardware & Cabinet Information Validation

VAL-22 and VAL-23 validate cabinet information completeness (Nokia: CABINET_R; Ericsson: vsDataCabinet) and board completeness including serial numbers and hardware versions.

## 20.9 GPS Validation

VAL-26 and VAL-27 validate GPS coordinate completeness and accuracy. Values outside the valid range (Lat: – 90 to +90, Long: –180 to +180) or coordinates of 0,0 are flagged as invalid.

# 21 Non-Functional Requirements

The following non-functional requirements govern the NETIQ platform. Targets marked as indicative should be confirmed and contracted per deployment.

|**Category**|**Requirement**|**Target / Notes**|
|---|---|---|
|**Performance**|Parse and audit large datasets within the cycle window.|~100,000+ cells processed in < 10 minutes.|
|**Performance**|Reports remain responsive on very large datasets.|Server-side pagination / filtering on multi- million-row reports (e.g. Wireline logical ~7.9M).|
|**Scalability**|Scale to national, multi-domain volumes.|Horizontal / vertical scaling of processing and storage.|
|**Availability**|Console availability for normal operations.|Minimum 99.5% uptime target.|
|**Reliability & Integrity**|Idempotent ingestion; no duplication; tolerant of a missed cycle.|Upsert on natural keys; deltas tracked via time stamps.|
|**Security**|Authentication, RBAC, session and credential controls.|RBAC on every circle / domain / action; session timeout; lock-out; password policy; secure endpoints.|
|**Auditability**|Logging of logins and significant actions.|Action / access audit trail retained per policy.|
|**Data Quality**|Continuous data-quality enforcement.|Validation, Duplicate and Mapping audits every cycle.|
|**Data Retention**|Configurable retention with historical access.|Configurable retention window set per deployment; aged-out elements in Deleted Reports.|
|**Usability**|Single,role-aware web console;no client install.|Consistent report grid;modern browser only.|
|**Maintainability**|Configurable parsers, rules and schedules.|Changes take effect on the next cycle.|
|**Interoperability**|Ingest multi-vendor CM formats;standard exports.|Excel / CSV export honouring active filters.|
|**Observability**|Platform and pipeline monitoring.|NMS health gauge, scheduler-completion checks, ’all systems operational’ indicator, logging / alerting.|
|**Backup & Recovery**|Regular backup and disaster recovery.|Backups of inventory, audit results and configuration;DRper Section 23.|
|**Capacity**|Infrastructure sized to estate volumes.|Sized per indicative volumes in Section 22.|
|**Multi-circle /** **Localisation**|PAN-India multi-circle operation.|Circle-scoped access and reporting via RBAC.|

# 22 Sizing, Capacity & Performance

## 22.1 Indicative Data Volumes

The platform is designed for national-scale, multi-million-record inventories. Indicative discovery volumes observed across the estate include:

|**Dimension**|**Indicative volume**|
|---|---|
|**Source NMS**|~18 systems|
|**Sites**|~46,000+|
|**Nodes**|~64,000+|
|**Cells**|~629,000+|
|**Hardware items**|~309,000+|
|**Wireline logical records**|~7.9 million(largest dataset)|

**Note:** Figures are indicative of current discovery scale and should be refreshed from the live platform for the delivered baseline.

## 22.2 Performance & Scalability

- Parsing / audit throughput target: large datasets (order of 100,000 cells) processed within the agreed cycle window.

- Reports paginate and filter server-side so multi-million-row datasets remain responsive.

- Capacity scales with collection frequency and estate growth; size compute, storage and database accordingly.

# 23 High Availability, Backup & Disaster Recovery

## 23.1 Availability

The solution targets high availability for the web / application tier so the console remains accessible during normal operations; the processing tier runs on the collection schedule and tolerates a missed cycle without data loss, since ingestion is idempotent.

## 23.2 Backup & Recovery

|**Aspect**|**Approach(to confirm per deployment)**|
|---|---|
|**Data backup**|Regular backup of the inventory, audit results and configuration store.|
|**Configuration backup**|Versioned backupof sources,rules,schedules and user / role data.|
|**RPO**|Bounded by backup frequency and the collection cadence.|
|**RTO**|Defined bythe recovery procedure and infrastructure.|
|**Disaster recovery**|Restore from backup to a standby environment; re-run collection to refresh.|

**To confirm:** Concrete RPO / RTO targets, backup schedules and DR topology are to be agreed with the customer and recorded here.

# 24 Deployment Model & Environment Requirements

## 24.1 Environments

|**Environment**|**Purpose**|
|---|---|
|**Development**|Build and unit-level verification.|
|**UAT / Staging**|Customer acceptance testing against production-like data.|
|**Production**|Live operation across in-scope circles and domains.|

## 24.2 Client Requirements

- A modern, up-to-date web browser; no local installation.

- Network access to the NETIQ console URL and valid credentials.

## 24.3 Server / Infrastructure Prerequisites

- Compute, memory and storage sized for the indicative volumes in Section 22.

- Database / storage for normalised inventory, audit results and retained history.

- Connectivity from collectors to each source NMS / EMS, and from users to the console.

**To confirm:** Exact operating system, database, CPU / RAM / disk and network specifications are deployment-specific and to be finalised with the infrastructure team.

## 24.4 Component & Process Deployment

The logical components in Section 7.6 are deployed across an application / web tier, a processing tier (collectors, parsers, audit / stitching / inference engines and the scheduler) and a data store. Tiers may be co-located for smaller deployments or separated for scale and resilience.

## 24.5 Network & Access

- Users reach the console over the network at the server URL (for example http://<server-ip>:8095).

- Collectors require connectivity and credentials to each source NMS / EMS.

- **To confirm:** Firewall / port and service-account requirements are confirmed per deployment.

## 24.6 Deployment Monitoring

Post-deployment health is observed through the platform’s NMS health gauge, the scheduler-completion record per domain and the ’all systems operational’ indicator, complemented by infrastructure-level monitoring of the tiers.

# 25 Security, Governance & Compliance

- RBAC: Role-based view/edit access is enforced for Circle/OEM/OSS roles.

- Audit Logs: All parser runs, rule changes, and model promotions are logged and version-controlled.

- Change Management: Rules are maintained in versioned YAML files; ML models are versioned and validated prior to promotion.

- Data Retention: A configurable purge / archival policy is implemented using partitioned DB storage and gzip archive jobs; the retention window is set per deployment. This policy is exposed in the UI for visibility.

- • **Authentication & Sessions:** Sign-in is via NETIQ's built-in login with a password policy (minimum length and complexity, periodic expiry, password history and lockout after repeated failed attempts) and a selfservice Forgot-Password flow; sessions expire after inactivity and return the user to the login screen.

- **SSO & Multi-Factor Authentication:** Where configured, NETIQ integrates with corporate single sign-on (SSO / LDAP) so the network account governs access, and supports optional Multi-Factor Authentication (MFA) requiring a second factor (authenticator app, e-mail or SMS) at sign-in.

# 26 Access Roles

NETIQ implements a three-tier access control model to ensure appropriate data visibility and modification rights across organizational levels:

#### Admin:

Administrators have full access across PAN India and all operational rights (Read, Write, Update, Delete, Approve). This role is restricted to a very limited number of personnel such as the product owner and tool superadmin.

#### Hub Lead:

Hub Leads have access to multiple circles with rights to Read, Update, and Approve. They are authorized to approve exceptions (Cell Name, Site ID, Node Name) and perform day-to-day metadata fixes. They do not have Write or Delete rights.

#### Circle User:

Circle Users have read-only access scoped to their assigned circle. This role is intended for Circle Operations staff who consume reports and dashboards without modifying the core database.

|**Role**|**Access Scope**|**Read**|**Write**|**Delete**|**Update**|**Approve**|
|---|---|---|---|---|---|---|
|Admin|PAN India|Yes|Yes|Yes|Yes|Yes|
|Hub Lead|Multiple Circles|Yes|No|No|Yes|Yes|
|Circle User|Circle-wise|Yes|No|No|No|No|

# 27 Operations, Monitoring & Support Model

## 27.1 Daily Operational Routine

5. Confirm the latest collection cycle completed (dashboard health / last-refreshed).

6. Review discovery counts and the NMS health gauge for anomalies.

7. Triage new high-severity audit findings and assign for correction.

8. Track stitch-percentage and data-quality trends over time.

## 27.2 Monitoring

- NMS health gauge and ’all systems operational’ indicator for platform health.

- Scheduler completion per domain each cycle.

- Audit-finding volumes and stitch percentage as data-quality measures.

## 27.3 Support Model & SLAs

|**Tier**|**Scope**|**Owner**|
|---|---|---|
|**L1**|First-line triage of anomalies and user queries.|NOC / Operations|
|**L2**|Data-quality investigation and source-correction coordination.|Operations / Audit / Admin|
|**L3**|Platform, rule and configuration issues.|Avendum support / Super Admin|

**To confirm:** Response and resolution SLA targets per severity and tier are to be agreed with the customer and recorded here.

## 27.4 Operational Runbook

9. Confirm each domain’s collection cycle completed (scheduler record / last-refreshed).

10. Review discovery counts and the NMS health gauge for unexpected drops.

11. Work new high-severity audit findings; coordinate source corrections.

12. Confirm corrected findings clear next cycle; track the stitch-percentage trend.

13. Review the reject summary and re-ingest corrected files where needed.

## 27.5 Monitoring Metrics

|**Metric**|**What it indicates**|
|---|---|
|**Scheduler completion per domain**|Whether each cycle ran and finished.|
|**Records loaded / rejected per cycle**|Ingestion health and source data quality.|
|**NMS health %**|Share of sources reporting healthily.|
|**Audit-finding volume by severity**|Data-quality trend over time.|
|**Stitch %**|End-to-end connectivity / reconciliation quality.|

## 27.6 Backup & Restore Procedure

- Back up the inventory, audit results and configuration (sources, rules, schedules, users / roles) on a regular schedule.

- To recover, restore the latest backup to a standby environment and re-run collection to refresh to the current cycle.

- Because ingestion is idempotent, re-running collection after a restore re-establishes the live state without duplication.

**To confirm:** Concrete backup frequency, RPO / RTO and DR topology are confirmed with the customer (see Section 23).

# 28 Implementation Approach & Rollout Plan

Delivery follows a phased approach that proves value early and scales in a controlled way.

|**Phase**|**Focus**|**Outcome**|
|---|---|---|
|**1 - Proof of Concept**|Core domains and the functionality list in Section 12.|Validated audit, inventory and dashboards.|
|**2 - Domain Expansion**|Onboard remaining domains (FTTH, Wireline, Transport detail).|Full multi-domain inventory.|
|**3 - Stitching &** **Analytics**|End-to-end stitching and AI inference at scale.|Topology and stitch-quality reporting.|
|**4 - PAN-India Rollout**|Scale to all circles;operationalise.|Production operation across the estate.|

## 28.1 Migration & Cutover

Because the platform is read-and-reconcile (it consumes source exports rather than owning the network), cutover is low-risk: collection is enabled per domain, the first cycles establish the baseline, and audits and stitching improve as source data is corrected. No destructive migration of source systems is required.

# 29 Training & Knowledge Transfer

Training is role-based and anchored on the companion NETIQ User Manual & Operations Guide, which documents every screen with navigation paths and step-by-step actions.

|**Audience**|**Training focus**|
|---|---|
|**End Users / Read-Only**|Navigation, dashboards, reports and exports.|
|**Operations / NOC**|Monitoring,anomaly triage,inventory validation,escalation.|
|**Audit**|Running and interpreting audits; exception handling and sign-off.|
|**Administrators**|User / role management,scheduler,rules and configuration.|

- Knowledge transfer covers architecture, data flows, rule configuration and operational runbooks.

- The User Manual serves as the durable reference after handover.

# 30 Change Management

NETIQ is designed with adaptability in mind. The following change management principles apply:

- Audit rule changes are maintained in versioned YAML configuration files.

- RAN parsing logic is modular, enabling easy updates without impacting the broader system.

- A feedback loop is established for scope expansion and enhancement following initial delivery.

# 31 Risks, Issues & Mitigation

|**Risk**|**Impact**|**Likelihood**|**Mitigation**|
|---|---|---|---|
|**Incomplete or delayed** **source exports**|Stale or partial inventory|Medium|Monitor scheduler completion; alert on missing cycles; agree source SLAs.|
|**Poor source data quality**|High audit-finding volume;low stitch %|Medium|Continuous audits; fix-at-source workflow; trend tracking.|
|**Inconsistent identifiers** **across sources**|Stitching gaps / duplicates|Medium|Normalisation rules; duplicate and mapping audits; AI inference.|
|**Volume growth beyond** **sizing**|Performance degradation|Low|Capacity planning (Section 22); server-side pagination;scale infrastructure.|
|**Access / RBAC** **misconfiguration**|Users see too much or too little|Low|Periodic access reviews; least-privilege role assignment.|

# 32 Acceptance & Sign-off

## 32.1 Acceptance Criteria

Acceptance is measured against the KPIs and acceptance criteria defined in Section 19 and validated through the test cases in Section 20. In summary, the solution is accepted when it reliably ingests the in-scope domains, produces accurate inventory and audit reports, surfaces dashboards and anomalies, and meets the agreed performance targets.

## 32.2 UAT Approach

- Validate against production-like data in the UAT environment.

- Confirm functional coverage (Section 12) and reporting / audit accuracy (Sections 15-18).

- Verify non-functional targets (Section 21, 22).

# 33 Out of Scope (Future Phases)

The following are not part of the current platform and are candidates for delivery in subsequent phases. This list is consistent with the Out of Scope items in Section 3.2.

|**Future capability**|**Description**|
|---|---|
|**Core Network audit (EPC / 5GC)**|Deep configuration and inventory audit of the packet / mobile core.|
|**IP / Router & optical domains**|Dedicated IP / router audit and optical / DWDM transport-layer coverage.|
|**Live OSS / NMS integration**|Real-time API-based collection in place of, or alongside, file-based CM dumps.|
|**External system integration**|Ticketing (ServiceNow / Remedy), planning tools and other OSS / BSS systems.|
|**Closed-loop automation**|Auto-remediation and approval-driven workflow orchestration.|
|**Predictive analytics**|Capacity forecasting and predictive anomaly detection beyond current trend analysis.|
|**Extended retention**|Long-term historical trending beyond the standard retention window.|

_Figure 33-1: NETIQ AI-based Audit Engine - implementation status and roadmap, with the AI/audit maturity progression._

# 34 Summary

This document defines the end-to-end solution for the NETIQ platform, covering audit, inventory and intelligence capabilities across the RAN, Microwave, UBR, Transport, FTTH and Wireline domains. It delivers a focused, production-ready foundation for:

- Parsing and auditing RAN and MW CM dumps from Ericsson and Nokia.

- Validating RAN inventory and configurations across 4G, 5G, and 2G technologies.

- Auditing MW/UBR transmission links, hardware, and IP configurations.

- Detecting anomalies, ghost elements, duplicate records, and configuration inconsistencies.

- Providing actionable reports and dashboards for RAN and MW teams.

- Enabling Planned vs Configured link validation for MW network compliance.

_Automated corrective actions, predictive recommendations and external system integrations are excluded from the current scope and will be evaluated for inclusion in subsequent phases._
