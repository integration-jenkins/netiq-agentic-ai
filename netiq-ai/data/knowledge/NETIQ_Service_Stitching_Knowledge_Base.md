# 1 Service stitching in brief

## 1.1 What service stitching is

Service stitching joins separate inventories into one end-to-end path for every RAN service. It starts from each IP record of the RAN IP Report and follows the service from the RAN node through its transmission (MW, UBR or FTTH) to the first Wireline node, then to the Aggregation Gateway (AGW, L3) and finally to the Core node, or to the EMS/NMS for management services.

The path in short: RAN → MW / UBR / FTTH → L2 (Access POP) → L3 (AGW) → Core or EMS/NMS.

Why it is needed: each domain (RAN, MW, UBR, FTTH, Wireline, Core) has its own reports, so nobody can see how a site really reaches the Core, and a missing link stays hidden. Stitching shows the full path hop by hop, gives it a confidence score and lists every gap with its reason.

It covers 2G, 3G, 4G and 5G services. It works only on deployed inventory from the NMS and on live configuration. It uses no performance KPIs and no alarms. Planned links are used only by the AI Audit Engine, as supporting evidence for a missing link.

## 1.2 The five steps of the stitching logic

All the steps of the stitching logic, in order:

- **Step 1 — RAN service and plane:** every IP record of the RAN IP Report becomes one service with the key RAN Node ID : Technology : Plane : IP address.
- **Step 2 — RAN cascade and parent transmission node:** check the RAN Cascade Report first, then find the one Wireline, MW, UBR or FTTH node the RAN node connects to. For MW the port with the highest VLAN match % wins. If nothing is on the site, look for an MW node with a free port within 100 metres.
- **Step 3 — Hop chain to the Wireline site:** follow the MW, UBR or FTTH Link Report hop by hop until a site with a Wireline node is reached.
- **Step 4 — L2 (Access POP) or L3 (AGW):** if the Gateway IP is on the first Wireline node, that node is the AGW (L3). If only the VLAN is there, it is the L2 (Access POP) and the AGW is searched next.
- **Step 5 — Core or EMS/NMS:** the AGW is joined to the Core node (user plane, control plane, ABIS) or to the EMS/NMS (management plane).

After the steps: the Error Report lists what failed, the AI Audit Engine suggests the missing links, and the confidence score gives the status.

## 1.3 What problems stitching solves

|Problem|How stitching solves it|
|---|---|
|Several MW ports can carry the same VLAN, so the right port is not clear|VLAN-group match: the port with the highest match % wins|
|It is not clear whether the first Wireline node is L2 or L3|Gateway IP found on the first Wireline node → L3 (AGW). Not found → L2|
|Some RAN sites have no MW, UBR or FTTH|Search within 100 metres for an MW node with a free ETH / GETH / FETH / SFP port|
|The Core may have no physical link from the AGW|Follow the Wireline links; if there is none, use an IP Cloud connection|
|Missing links stay hidden in normal reports|The AI Audit Engine flags every gap with its evidence and a suggestion|

## 1.4 The six layers of the stitching solution

The stitching solution is a pipeline of six layers. Each layer passes its result to the next one:

- **L-1 Ingest and normalise:** collects the NMS data of all vendors and brings it into one common format.
- **L-2 Service entity and plane:** builds one unique service key per RAN IP and sets the plane.
- **L-3 Transmission path discovery:** finds the parent MW, UBR or FTTH node and follows the hops.
- **L-4 Wireline POP classification:** decides whether the first Wireline node is L2 (Access POP) or L3 (AGW).
- **L-5 Core node association:** takes the Destination Node IP of the RAN node from the Core IP Report and connects the AGW to that Core node by a Wireline link or an IP Cloud.
- **L-6 Output and confidence:** publishes the stitching report for every service, scores it and flags the gaps.

The AI Audit Engine runs after each publish and sends its corrections back from layer 6 to layer 1. This is the audit feedback loop.

Output views: the end-to-end stitching report, the service stitching view, the connection topology view, the map view, the AI audit dashboard with flags, and the confidence score and KPI report.

## 1.5 Input reports used by stitching

Stitching reads these reports:

|Report|Domain|Main fields used|
|---|---|---|
|RAN IP Report|RAN|Node ID, IP Address, VLAN, Gateway IP, Subnet, Node Type, Latitude, Longitude|
|RAN Cascade Report|RAN|RAN Node ID, Site ID, Cascade Status, connected RAN node|
|Transmission Node Report|MW / UBR|Node ID, Node Type, Site ID, EMS/NMS IP, Node Category (MW or UBR)|
|Port Report|MW|Node ID, Port Name, Port Type, VLAN Trunk, Port Status|
|MW Link Report|MW|Link ID, Site 1, Site 2, NE ID 1, NE ID 2, TX and RX frequency, cabinet, shelf, slot and port|
|UBR Link Report|UBR|Transmission Link ID, Site 1, Site 2, Node 1 ID, Node 2 ID, cabinet, shelf, slot and port|
|FTTH Node Report|FTTH|NE ID, NE Name, OLT Name, Site ID, M6 Location|
|FTTH Link Report|FTTH|Node A ID and interface, Node B ID and interface, Accuracy Level|

The other input reports of stitching:

|Report|Domain|Main fields used|
|---|---|---|
|Wireline Node Report|Wireline|NE ID (IP), NE Name, Site ID, Model, Node Type, Manufacturer, Tier, M6 Location, Node Domain|
|Wireline Link Report|Wireline|Link Name, Node A ID, Node B ID, Link Label|
|Wireline IP_VLAN Report|Wireline|Node ID, Node Name, Site ID, Node Interface, Physical Interface, Port Label, VLAN ID, SVLAN, WAN IP, L2 and L3 Circuit ID, L2VPNID_Name|
|Core IP Report|Core|Destination Node IP, Destination Node Name, Site ID, Node Type, EMS IP, IP Name|
|Site Report|All|Site ID, Latitude, Longitude|
|Hardware Report|MW / UBR|Port MAC Address, port type, slot and port|
|Planned Vs Configured Link Report|MW|Planned HOP Site A, Planned HOP Site B, Planned HOP NMS Status (AI audit only)|

## 1.6 Change history of the stitching logic

|Date|Changed by|What changed|
|---|---|---|
|08-04-2026|Prachi Soor|MW Node Report and UBR Node Report became the Transmission Node Report with Node Category MW or UBR|
|14-04-2026|Prachi Soor|TXN Link ID logic|
|23-04-2026|Ankit Bhardwaj|Confidence score method|
|28-04-2026|Ankit Bhardwaj|L2 to AGW (L3) discovery and TXN Link ID logic|
|04-05-2026|Mohan Saini|AGW (L3) discovery when the first Wireline node is L2|
|06-05-2026|Prachi Soor|Latitude and longitude columns, site location logic, input data sources|
|07-05-2026|Nitesh Kumar|AI audit for service stitching|
|07-06-2026|Nitesh Kumar|WAN IP matching with several comma-separated WAN IPs|
|30-06-2026|Prachi Soor|Check of another IP of the same service before giving Default_AGW|

The latest changes of the stitching logic:

|Date|Changed by|What changed|
|---|---|---|
|19-09-2026|Mohan Saini|L2 and L3 circuit labels added|
|28-09-2026|Mohan Saini|Port Type removed from the stitching report, FETH ports added for internal links, free port selection for AI-inferred links|
|05-10-2026|Prachi Soor|Confidence score revised|
|13-10-2026|Ankit Bhardwaj|Free IF ports of UBR and MW added to the Key ID, port selection for location-based suggestions|
|27-10-2026|Ankit Bhardwaj|MPLANE and BTSMPLANE service types added, with the EMS/NMS as their destination|
|16-12-2026|Mohan Saini|New columns L2_ME_Label, L2_LOC_CODE, L2_PORT_Label, L3_ME_Label, L3_LOC_CODE and L3_PORT_Label|

## 1.7 Data that stitching does not use

Stitching doesn't use alarms, performance KPIs or counters. It works only on the deployed inventory and the live configuration (IP addresses, VLANs, ports and links) that NETIQ collects from the NMS. Planning data is not used in the five steps. Only the AI Audit Engine uses planned links, to suggest a missing link. Stitching doesn't change anything in the network.

# 2 Step 1: RAN service and plane

## 2.1 How a RAN service is identified

The RAN IP Report is the primary source of stitching. Every IP address record in it becomes one service.

The unique service key (composite key) is: RAN_Node_ID : Technology : Plane Type : IP_Address. Example: MRBTS-90550:4G:UP:100.120.0.90. This key uniquely identifies every row of the end-to-end stitching report.

|Part of the service|Taken from|
|---|---|
|RAN Node ID|Node ID|
|Technology|Node Type: eNodeB or SRANBS → 4G, gNodeB → 5G|
|Plane Type|Description / interface of the IP record|
|Source IP|IP address of the service, IPv4 or IPv6|
|Gateway IP|Gateway of that plane|
|VLAN|Service VLAN. It is the primary match key of stitching|

## 2.2 Planes and service types of each technology

|Technology|Plane|Service type (interface)|
|---|---|---|
|2G|ABIS or ABIS/BTSMPLANE|ABIS|
|2G|BTSMPLANE|OAM|
|3G|UPLANE|IUB|
|3G|MPLANE|MUB|
|4G|UPLANE|S1-U|
|4G|CPLANE|S1-MME|
|4G|MPLANE|OAM|
|5G|UPLANE|N3 / S1-U|
|5G|CPLANE|N2 / S1-MME|
|5G|MPLANE|OAM (O1)|

UPLANE (UP) is the user plane and carries customer traffic. CPLANE (CP) is the control plane and carries signalling. MPLANE and BTSMPLANE (MP) are the management plane and carry operation and maintenance traffic. ABIS is the 2G interface between the BTS and the BSC.

# 3 Step 2: Parent transmission node of a RAN node

## 3.1 Order in which the parent transmission node is searched

If the site has no MW node, a UBR node is used. If it has no UBR node either, an FTTH node is used. If it has none of them, an MW node within 100 metres is searched, and only when that fails is the NO_TX_NODE flag raised.

The parent transmission node is the MW, UBR, FTTH or Wireline node the RAN node is connected to. It is searched in this order:

1. **RAN cascade:** look up the RAN node in the RAN Cascade Report and follow the chain to the last RAN node that faces transmission.
2. **Direct Wireline:** a Wireline node on the same site that carries the RAN VLANs. It is preferred when it carries all of them, because the path is direct.
3. **MW:** an MW node on the same site, chosen by VLAN match %.
4. **UBR:** if there is no MW node, a UBR node on the same site.
5. **FTTH:** if there is neither MW nor UBR, an FTTH ONT on the same site.
6. **Proximity:** if the site has none of them, an MW node with a free port within 100 metres.

If nothing is found, the NO_TX_NODE flag is raised.

## 3.2 RAN cascade rule

A RAN cascade means one RAN node reaches transmission through another RAN node, for example RAN A → RAN B → MW. Before choosing the parent transmission node, stitching looks up the RAN Node ID and Site ID in the RAN Cascade Report.

- **Standalone:** the cascade status is Standalone, or the node has no record there. Search the parent directly for this RAN node.
- **Cascaded:** any other status. Find the next connected RAN node and create the RAN-to-RAN link.
- **Several RAN nodes:** repeat the look-up for each next RAN node until the one connected to transmission is reached.
- **Loop prevention:** remember every node visited on the path and skip any link that goes back to a visited node, also back to the source.
- **Parent selection:** the Wireline, MW, UBR and FTTH rules apply only to the last RAN node, the one facing transmission.
- **Service continuity:** the original RAN Node ID, service MAC, VLAN, technology, plane and IP address are kept along the whole path.

Examples of RAN cascade paths:

|Case|Path|
|---|---|
|Standalone|RAN A → MW|
|No cascade record|RAN A → Wireline|
|Single cascade|RAN A → RAN B → UBR|
|Multiple cascade|RAN A → RAN B → RAN C → MW|
|FTTH cascade|RAN A → RAN B → FTTH → Wireline|
|Circular mapping (loop)|RAN A → RAN B, the link back to RAN A is skipped|

## 3.3 Parent uniqueness rule: only one active parent per RAN node

A RAN node has only one active parent transmission connection for all its services.

- Once a valid parent (MW, UBR, FTTH or Wireline) is found, the same RAN-to-transmission connection is reused for every service of that RAN node. No second physical connection is created because another service or IP points to another node.
- For MW the highest VLAN match % wins, and a tie is decided by the lowest port index. The other candidates are not stitched as extra parents.
- If the VLAN of one service conflicts with the parent already found, that service goes to the AI audit as an exception.

Example: MRBTS-902310 has three 4G VLANs (user, control and management plane) and its parent MW node carries only one of them. The port of that VLAN is used for all three services, and also to find the AGW or Access node.

## 3.4 Connection hierarchy, Wireline or MW: which connection is chosen when VLANs are missing on one of them

- **All RAN VLANs are on Wireline:** Wireline is chosen and MW is skipped, because the path is direct. RAN → Wireline.
- **All RAN VLANs are on both Wireline and MW:** Wireline is chosen, because the path is direct. RAN → Wireline.
- **All RAN VLANs are on Wireline, only some on MW:** Wireline is chosen. RAN → Wireline.
- **Some RAN VLANs are missing on Wireline, all are on MW:** MW is chosen as the parent. RAN → MW → Wireline.
- **No RAN VLAN is on Wireline, all are on MW:** MW is chosen as the parent. RAN → MW → MW → Wireline.
- **Only some RAN VLANs are on Wireline and only some on MW:** the AGW configuration is checked and the AI suggestion is followed (AI audit).
- **No RAN VLAN is on Wireline, some are on MW:** MW is only a candidate. The matched VLAN is followed and the AGW is checked for all (AI-suggested RAN → MW).
- **No RAN VLAN is on MW or on Wireline:** no confirmed link is created only because the nodes are on the same site. The case goes to the AI audit, planning or fallback logic.

UBR or FTTH takes the place of MW when no MW node is present.

## 3.5 Direct Wireline connection of a RAN node

A RAN node is directly connected to Wireline when its Site ID in the RAN IP Report is also in the Wireline Node Report.

- **RAN directly to AGW (L3):** the RAN VLAN matches VLAN ID and the RAN Gateway IP matches WAN IP in the Wireline IP_VLAN Report.
- **RAN directly to L2 (Access POP):** only the VLAN matches. The Gateway IP is not there or matches no WAN IP.
- **Neither:** look for an MW node on the site and trace the path to the L2 from there.

## 3.6 MW node: VLAN match percentage (VLAN group probability match)

For MW, stitching compares the whole VLAN group of the RAN site with every port and doesn't need an exact match on one port.

1. Take all VLANs of the RAN site for the same technology from the RAN IP Report. This is the VLAN group.
2. For every MW node on the same site, scan all ETH, GETH, FETH and SFP ports in the Port Report (VLAN TRUNK).
3. For each port: Match % = (VLANs in common with the RAN VLAN group) ÷ (total VLANs in the RAN VLAN group) × 100.
4. Several ports qualify: the highest match % wins. A tie goes to the lowest port index.
5. Several MW nodes qualify: the node whose best port has the highest match % wins.
6. No MW node on the site: go to the UBR check.

Example: the RAN VLAN group has 4 VLANs and a port carries 3 of them, so Match % = 3 ÷ 4 × 100 = 75%.

## 3.7 VLAN match threshold and priorities

The default VLAN match threshold is 70%. It can be set for each circle.

- **Priority 1:** 100% of the RAN VLANs match the VLAN TRUNK of the port.
- **Priority 2:** 80% match.
- **Priority 3:** 70% or more match.

A match below the threshold is recorded with the VLAN_MISMATCH flag and goes to the AI Audit Engine. The AI audit runs the check again with a lower threshold of 50%, records the partial match and marks it for review.

## 3.8 UBR node: how it is selected in stitching

1. If the RAN site has no MW node, look in the Transmission Node Report for a node with Node Category UBR on the same site.
2. A UBR node on the same site is only a candidate. The path is confirmed only when the next connected MW or Wireline node carries the RAN service VLAN.
3. Follow the UBR Link Report from the site through each connected UBR node. Skip nodes already visited.
4. At the first MW node check VLAN TRUNK in the Port Report. At the first Wireline node check VLAN ID in the Wireline IP_VLAN Report.
5. If the VLAN is not there, drop that candidate and try another connected path. If none qualifies, keep the last verified hop for the audit.
6. If there is no UBR node either, go to the FTTH check.

The RAN VLAN is never compared on the UBR node itself, because UBR has no VLAN report. The default interfaces are RAN 0/1 and UBR 0/2, used when the real ones are not available.

## 3.9 FTTH node: fallback when there is no MW and no UBR

If the RAN site has neither MW nor UBR, stitching looks for an FTTH ONT on the same site in the FTTH Node Report.

- If one is found, an internal link is created between the RAN node (Site A) and the FTTH node.
- Then the route is traced from FTTH Site A to FTTH Site B in the FTTH Link Report, using its accuracy chain L1 → L2 → L3 → L4.
- FTTH Site B connects directly to a site with a Wireline node.

No MAC check and no VLAN check is done on FTTH nodes.

## 3.10 Proximity search: no transmission node on the site (100 metres)

When the RAN site has no MW, UBR or FTTH node:

1. Work out the distance from the RAN site to all MW sites with the Haversine formula.
2. Keep only the sites within 100 metres.
3. On each of them look in the Port Report for a free ETH, GETH, FETH or SFP port (not in the MW Link Report as Site 1 or Site 2) whose VLAN TRUNK has at least one RAN VLAN.
4. If one is found, create a SUGGESTED internal link between the RAN node and that MW node, with TX_SUGGESTION_FLAG = Y, SUGGESTION_METHOD = PROXIMITY_100M and the distance.
5. If no site qualifies, raise the NO_TX_NODE flag and look for the L2 by Gateway IP only, without a transmission chain.

## 3.11 Default interfaces (ports) between RAN and UBR, FTTH, MW or Wireline

The default interfaces are used only when the real interface is not available in the reports:

|Connection|RAN side|Other side|
|---|---|---|
|RAN to UBR|0/1 (slot 0, port 1)|UBR 0/2 (slot 0, port 2)|
|RAN to FTTH|0/1 (slot 0, port 1)|FTTH 1/1 (slot 1, port 1)|
|RAN to MW|GETH 0/1|The matched MW port, no default|
|RAN to Wireline|SFP 0/1|Node Interface of the Wireline node, no default|
|UBR to Wireline|UBR GETH 0/2|Node Interface of the Wireline node, no default|

# 4 Step 3: Hop chain to the Wireline site

## 4.1 MW hop chain

After the parent MW node is found, stitching follows the MW Link Report from the RAN side to the first site with a Wireline node:

1. From the MW node of the RAN site, find the next MW node at the other end of the link.
2. At each hop check that the RAN VLAN is present on the outgoing and incoming ports, with the same VLAN match rule.
3. If the VLAN disappears at a hop, raise the MISSING_TX_HOP flag and continue from the last confirmed hop.
4. Stop at an MW node on a site that is in the Wireline Node Report, and create the internal link between that MW node and the Wireline node.
5. On the Wireline node, first look for the RAN service MAC in the Wireline IP_VLAN Report and take its Node Interface. If the MAC is missing or doesn't match, use the VLAN. A missing MAC alone is not an error.
6. If the VLAN also fails, try another MW hop chain to a Wireline node that carries the same RAN VLAN.

## 4.2 UBR hop chain

After the parent UBR node is found, stitching follows the UBR Link Report to the first site with a Wireline node:

1. From the UBR node of the RAN site, find the next UBR node at the other end of the link.
2. No VLAN check is done on the UBR hops. The path is found only by Site A and Site B.
3. UBR to MW: the connected MW port must carry the RAN VLAN before the link is confirmed.
4. UBR directly to Wireline: the Wireline interface must carry the RAN VLAN. The RAN MAC then chooses among the interfaces with that VLAN. A MAC match alone can't confirm the path.
5. Stop at an MW or UBR node on a site that is in the Wireline Node Report. Skip nodes already visited.

When an MW port has to be chosen towards the Wireline node, the interface priority is SFP → FETH → GETH → ETH.

## 4.3 FTTH hop chain

After the FTTH node is found, an internal link is created between the RAN node and the FTTH node with the default interfaces RAN 0/1 (slot 0, port 1) and FTTH 1/1 (slot 1, port 1). Then:

1. Follow the FTTH Link Report from the ONT on the RAN side to the next node (OLT, Site B).
2. No VLAN check is done. The route is found only by Site A and Site B.
3. If the other end has an MW node and is not a Wireline site, create an internal link with the MW node by the VLAN match rule.
4. Stop at an MW or FTTH node on a site that is in the Wireline Node Report.
5. On the Wireline node, match the RAN service MAC first. If it is missing or doesn't match, use the service VLAN.

Every FTTH hop is kept in the path.

## 4.4 Loop prevention: how stitching avoids loops

Stitching remembers every node visited since the source RAN node. Before a RAN, MW, UBR, FTTH or Wireline hop is added, a link that returns to a node already on the path is skipped. So the path never goes in a circle.

## 4.5 Difference between the MW, UBR and FTTH checks

|Check|MW|UBR|FTTH|
|---|---|---|---|
|Link report followed|MW Link Report|UBR Link Report|FTTH Link Report|
|VLAN checked on its own hops|Yes, at every hop|No|No|
|VLAN checked on the next node|Yes|Yes, on the next MW or Wireline node, mandatory|Only when the MAC doesn't match|
|MAC used to choose the port|Yes, first|Yes, when available|Not on FTTH, only on the next node|

# 5 Step 4: L2 (Access POP) and L3 (AGW)

## 5.1 L2 and L3 classification by the Gateway IP rule: Case A, Case B and Case C

The first Wireline node of the path is either the L2 (Access POP) or the L3 (AGW). Stitching takes the Gateway IP of the service from the RAN IP Report and looks for it under WAN IP of that node in the Wireline IP_VLAN Report.

|Case|What is found on the first Wireline node|Result|
|---|---|---|
|Case A|Gateway IP (with or without the VLAN)|The node is the AGW (L3). There is no separate L2 in this path. Go to the Core step|
|Case B|Only the VLAN|The node is the L2 (Access POP). Search the AGW next|
|Case C|Neither Gateway IP nor VLAN|Try another Wireline node through another service path and check again. If it is still not found, it goes to the AI audit|

If WAN IP has several addresses separated by commas, the Gateway IP is compared with each one.

## 5.2 AGW (L3) discovery after an L2 is found

1. Match the RAN VLAN with VLAN ID in the Wireline IP_VLAN Report to find the connected L2 node.
2. From that L2 node follow the Wireline Link Report to the next Wireline node that has the RAN Gateway IP under WAN IP. This node is the AGW (L3), and a physical connection L2 → AGW is created.
3. If no link leads to it, search all Wireline nodes for the Gateway IP and VLAN together, or for the Gateway IP only. If a node is found, it is the AGW, and a default cloud connection L2 → AGW is created.
4. If the Gateway IP is on no Wireline node, the AGW is written as Default_AGW, the MISSING_AGW flag is raised and the AGW stays unresolved until the audit.

Every L2 must be connected to its AGW: by a physical connection if the Wireline Link Report has one, otherwise by a default cloud connection.

## 5.3 Same-service check with an alternate IP (Case D): another IP of the service is already on an AGW

Before Default_AGW is given, stitching checks whether another IP of the same RAN Node ID, technology and plane is already stitched to a real AGW. This happens when a node has several 4G S1-U addresses, for example IPv4 and IPv6, and only one has a live gateway configuration.

- The AGW found for the other IP is only a reference. It is not given to the unmatched IP automatically.
- The unmatched IP is checked with its own VLAN and Gateway IP. If it has no live AGW configuration, Default_AGW is not created just to complete the path.

That service is recorded as: status UNRESOLVED, audit flag MISSING_AGW / SUSPECT_NON_LIVE_SERVICE, remark "Same Technology/Plane service is active on identified AGW through another IP/IP version". The other AGW may be shown as Reference AGW.

## 5.4 Solid and dashed lines in the stitching view

A solid line is a physical connection: the link is in the link report. A dashed line is an IP Cloud (logical) connection: both ends are known, but no physical Wireline link is found between them, for example L2 → AGW or AGW → Core.

# 6 Step 5: Core and EMS/NMS

## 6.1 How the Core node is found and associated with the AGW (user plane, control plane and ABIS)

1. After the AGW is confirmed, match the Node ID of the RAN IP Report with the Node ID of the Core IP Report and take the Destination Node IP.
2. Choose the Core record by plane: UPLANE → IP Name S1-U, CPLANE → IP Name S1-MME. If several records fit, any one is used.
3. Look in the Wireline Link Report for a link from the AGW site to a Core site. If there is one, create a physical connection AGW → Core (solid line).
4. If there is none, create an IP Cloud connection from the AGW to the Core node.
5. If the Destination Node IP is not in the Core IP Report, raise the MISSING_CORE flag.

|Plane|Core node in 4G|Core node in 5G|
|---|---|---|
|UPLANE|SGW|UPF|
|CPLANE|MME|AMF|

## 6.2 Destination of the management plane (MPLANE and BTSMPLANE)

Management services end at the EMS/NMS, not at a Core node. After the AGW is confirmed, the EMS IP and EMS Name of the service are taken from the RAN IP Report as the Z-end node. The node type is always EMS/NMS.

# 7 Internal links, ports and MAC checks

## 7.1 Internal link rules

An internal link joins two nodes on the same physical site. Internal links are created before the links between sites.

|Condition|Link created|Priority|
|---|---|---|
|RAN and MW node on the same site|RAN ↔ MW, by VLAN match on ETH, GETH, FETH or SFP|Priority 1, same site and domain|
|RAN and UBR node on the same site|RAN ↔ UBR, the VLAN must be on the next MW or Wireline node|Priority 1, same site and domain|
|MW and Wireline node on the same site|MW ↔ Wireline, by VLAN match|Priority 2, same site, other domain|
|FTTH ONT and Wireline node on the same site|FTTH ONT ↔ Wireline, by the FTTH link|Priority 2, same site, other domain|
|UBR connects to MW on another site|UBR ↔ MW, by the UBR Link Report|Priority 2, link between sites|
|RAN-only site with an MW node within 100 metres|RAN ↔ MW, marked SUGGESTED|Priority 3, proximity fallback|

## 7.2 How the MAC address is used in stitching: priority for choosing the port

For an internal link the MAC address is the first evidence for the real port pair, before VLAN, port type or default ports. MAC values are compared without spaces and without looking at capital letters.

- **Priority 1:** the MAC matches in both directions on the same port pair.
- **Priority 2:** the MAC matches in one direction and the RAN VLAN supports it.
- **Priority 3:** the RAN service MAC is missing; use the MAC of the next RAN node of the cascade, or transmission evidence.
- **Priority 4:** no usable MAC; use the VLAN match % and the port type priority.
- **Priority 5:** nothing is available; use the default port.

If the two directions point to different port pairs, the link is not confirmed automatically. The fallback logic continues and the link is flagged for review.

## 7.3 How the interface is chosen in each domain

- **RAN:** the interface comes from Port Index in the RAN IP Report.
- **MW and UBR:** the RAN MAC is searched in Port MAC Address of the Hardware Report on ETH, GETH, RJ45, FETH and SFP ports, first on the same site, then within 100 metres. The port type, slot and port index of the matched port give the interface. If the MAC is missing, MW uses the VLAN match. UBR follows its links, and the next MW or Wireline node must carry the VLAN.
- **FTTH:** the interface comes from the FTTH Link Report. MAC and VLAN checks are skipped, and every FTTH hop is kept.
- **Wireline:** Node Interface is taken from the Wireline IP_VLAN Report, by the RAN MAC first and then by the VLAN. After a UBR node the VLAN is required even if the MAC matches.

## 7.4 RAN to RAN connection on the same site

- Look up the RAN node in the RAN Cascade Report. Standalone or no record: search the transmission node directly.
- Cascaded: follow the next RAN Node ID and use the interfaces reported at both ends. Repeat for every next node.
- The original service MAC of the source RAN node is used along the whole path.
- Only the last RAN node connects to MW, UBR, FTTH or Wireline.
- A node already visited is skipped, an existing link is reused, and a new link needs both interfaces free.

Example: RAN A → RAN B → RAN C → MW 01 → Wireline. RAN A and RAN B are Cascaded, RAN C is Standalone and connects to MW 01.

If more than one next RAN or transmission node is possible, the link is not confirmed automatically and is flagged for review.

## 7.5 MW to MW connection by MAC address

- **Ericsson, Huawei and Aviat:** the RAN port MAC is followed from the RAN towards Wireline. The MW Ethernet port that has learned this MAC is chosen for the internal link.
- **Different vendors:** the port pair that shows the same RAN MAC on both sides is chosen.
- **Ceragon:** RAN MACs are not found on Ceragon nodes, so the Local Port MAC and the Neighbor MAC of the two nodes are compared.

In the forward direction the RAN MAC is seen on the next node. In the reverse direction the MAC of the next node is seen on the first one. Both together confirm the port pair, and the VLAN is supporting evidence.

Example: RAN node LDE7079 has the service MAC 98:C5:DB:5C:98:D5. It is learned on port 1/0/5 of DLMW7079-3, then on port 1/1/1 of DLMW16081-13 across the link 16081-7079, and then on port 1/2/4 of DLMW16081-4, which faces Wireline.

## 7.6 Ceragon MW nodes: local and neighbour MAC

Two Ceragon nodes are connected only when both are true: the Local Port MAC of node A equals the Neighbor MAC of node B, and the Neighbor MAC of node A equals the Local Port MAC of node B.

- Only one side matches: it stays a candidate and must be checked with the VLAN.
- No side matches: no Ceragon MW to MW link is created automatically.
- RAN to a Ceragon node is found with the VLAN match rule and the port type priority (ETH, GETH, FETH, SFP).

Example: node 157_MH has Local Port MAC F4:B5:BB:BA:09:D0 and Neighbor MAC F4:B5:BB:98:FB:F5. Node 26A_MH has the same two values the other way round, so the two nodes are connected.

## 7.7 UBR to MW and UBR to UBR connection

- **UBR to MW:** the UBR end comes from the UBR Link Report and any MAC evidence. The link is confirmed only if the connected MW port carries the RAN service VLAN in VLAN TRUNK. The RAN MAC and the ETH / GETH / FETH / SFP priority choose among the MW ports. The RAN VLAN is never required on the UBR node.
- **UBR to UBR:** the RAN MAC on the first UBR port must also be on the next UBR port, and the MAC of the next UBR port must be visible on the first one. For links between two sites, the UBR Link Report and its Transmission Link ID stay the final word.

## 7.8 One interface, one link: interface exclusivity rule

Before an internal hop is added:

- A node already visited on the path is skipped.
- The pair of nodes and interfaces is compared in both directions. If the same pair already exists, its TXN Link ID is reused and the duplicate is logged.
- An interface is never given to two different neighbours. Both interfaces must be free and are reserved together.
- If one is busy, the next free interface that fits the rules is tried. If none fits, the case goes to the AI audit.

# 8 TXN Link ID (connection name)

## 8.1 What the TXN Link ID is

The TXN Link ID is the name of one connection (hop) in the stitching report. An internal link has both ends on the same site, and its name is built from the node names and interfaces:

<Site A node name> <Port type> <Slot>/<Port> _ <Site B node name> <Port type> <Slot>/<Port>

If the Z-end is a Wireline node, the last part is <Site B node name> <Node interface>. An external link joins two different sites, and its name comes from the link report of that domain.

Example of an internal RAN to MW link: MRBTS-803158_MH_ZQ_T_KTH3158 GETH 11/5 - KTH3158 GETH 2/5.

## 8.2 TXN Link ID of internal links (same site)

|Connection|How the two ends are named|
|---|---|
|RAN to RAN|One ID per hop of the cascade, with port type, slot and port at both ends|
|RAN to MW|RAN default GETH 0/1. MW: port type, slot and port of the matched port|
|RAN to UBR|RAN default GETH 0/1. UBR: port type, slot and port from the UBR inventory|
|RAN to FTTH|RAN default SFP 0/1, FTTH default SFP 0/2|
|RAN to Wireline|RAN default SFP 0/1. Wireline: Node Interface by MAC, then by VLAN|
|UBR to Wireline|UBR default GETH 0/2. Wireline: the VLAN is required, the MAC chooses the interface|
|FTTH to Wireline|Link Name of the Wireline Link Report. If there is none: <FTTH node name>_SFP - <Wireline node name>_SFP|
|MW to Wireline|MW port by VLAN, priority SFP → FETH → GETH → ETH. Wireline: MAC, then VLAN, then "Wireline Cloud"|
|MW to MW, UBR to MW|Ports with the highest VLAN match and the same port type. A blank port type becomes GETH|

Default values are used only when the real port details are not available.

The format for MW to Wireline is <MW node name> <Port type> <Slot>/<Port> _ <Wireline node name> <Node interface>. For MW to MW and UBR to MW it is <node name> <Port type> <Slot>/<Port> at both ends.

## 8.3 TXN Link ID of external links (different sites)

The TXN Link ID is the link name. The link name between the AGW (L3) and the Core is <AGW node name>_IPCloud - <Destination node name>_IPCloud.

|Connection|TXN Link ID|
|---|---|
|MW to MW|Link ID of the MW Link Report|
|UBR to UBR|Transmission Link ID of the UBR Link Report|
|FTTH to FTTH|<Site A node name> <Node A interface> _ <Site B node name> <Node B interface>, from the FTTH Link Report|
|L2 to L2, or L2 to AGW (L3)|Link Name of the Wireline Link Report. If there is none: <L2 node name>_Wireline_Cloud - <L3 node name>_Cloud_IP|
|AGW (L3) to Core|<L3 / AGW node name>_IPCloud - <Destination node name>_IPCloud|

# 9 Site location and circuit labels

## 9.1 Site location on the map: latitude and longitude in the stitching report

The Site ID of the A-end and of the Z-end is looked up in the Site Report, and its latitude and longitude are used. If a site has none there, the default latitude and longitude from the default list are used. The default is never used for Core sites. If a site is missing on the map or shown at a wrong location, check and correct its latitude and longitude in the Site Report.

## 9.2 Circuit label L3

CIRCUIT LABEL (L3) is the L3 Circuit ID of the Wireline IP_VLAN Report.

- **Normal rule:** find the row where the Gateway IP is under WAN IP and the VLAN is under VLAN ID, and take its L3 Circuit ID. If the AGW was found by Gateway IP only, the VLAN is ignored.
- **Special case:** the RAN reaches the AGW directly, and the AGW node is Tier T5 or CSR (Manufacturer ECI). Find the row with that Node Name and VLAN where the Gateway IP is not under WAN IP, and take its L2 Circuit.
- **Fallback, only when the normal rule fails:** take the L2VPNID_Name of the row with the Gateway IP. Find another row with the same L2VPNID_Name where the Gateway IP is not under WAN IP and the VLAN is under SVLAN, and take its L2 Circuit ID.

In the special case and the fallback the AGW interface is also updated from Physical Interface of that row, or from Node Interface if Physical Interface is blank. In the fallback the AGW node name is updated too.

## 9.3 Circuit label L2

CIRCUIT LABEL (L2) is the L2 Circuit of the Wireline IP_VLAN Report. Find the row with the Access POP (L2) node name and the VLAN, where the Gateway IP is not under WAN IP, and take its L2 Circuit. If no row has both the node and the VLAN, the label stays empty.

## 9.4 Several circuit labels match

For both the L2 and the L3 circuit label:

- Rows whose Physical Interface has "dummy" or "lag" are ignored. A row with a number after "Port=" is preferred.
- Different labels: all unique labels are shown.
- The same label in all rows: it is shown once.

## 9.5 New label columns: ME label, LOC code and port label

These six columns were added on 16-12-2026:

|Column|What it shows|Source|
|---|---|---|
|L2_ME_Label|Node name of the L2 (Access POP) node|L2 logic of stitching|
|L2_LOC_CODE|Location code (M6 Location) of that L2 node|Wireline Node Report|
|L2_PORT_Label|Port label of the L2 node|Wireline IP_VLAN Report, Port Label|
|L3_ME_Label|Node name of the AGW (L3) node|L3 logic of stitching|
|L3_LOC_CODE|Location code (M6 Location) of that AGW node|Wireline Node Report|
|L3_PORT_Label|Port label of the AGW node|Wireline IP_VLAN Report, Port Label|

Several values are separated by a semicolon (;) and kept in the same order in all three columns. The same node name with the same port label is shown once. With different port labels it is repeated. If no VLAN is on the node, only the node name is shown. The same rules apply to AI-suggested cases.

# 10 Error Report of stitching

## 10.1 What the Error Report is

The Error Report is made after the stitching steps and before the AI audit. It lists every service that could not be stitched fully, with the step that failed. One service can have more than one error category.

It must show: RAN Node ID, technology, plane or service type, VLAN, Gateway IP, last successfully stitched node, failed stitching step, error category, source report, stitching status and remarks.

## 10.2 All error categories (reasons why a service is not stitched)

There are 19 error categories:

- BLANK_GATEWAY_AND_VLAN: Gateway IP and VLAN are both blank in the RAN IP record.
- BLANK_GATEWAY_IP: Gateway IP is blank.
- BLANK_VLAN: VLAN is blank.
- MISSING_AGW: no valid AGW is found.
- MISSING_CORE: no Core or NMS destination is found.
- MW_CHAIN_NO_WIRELINE: the MW hop chain doesn't reach a Wireline site.
- UBR_CHAIN_NO_WIRELINE: the UBR hop chain doesn't reach a Wireline site.
- FTTH_CHAIN_NO_WIRELINE: the FTTH hop chain ends or loops before a Wireline site.
- NO_L2_L3_REACHED: the path reaches neither L2 nor AGW.
- NO_TX_NODE: no MW, UBR, FTTH or Wireline node on the site or nearby.
- NO_VLAN_ON_MW_PORT: the RAN VLAN is not on the MW port.
- NO_VLAN_ON_WIRELINE_SITE: the RAN VLAN is not on the Wireline site.
- UBR_LINK_NOT_FOUND: the UBR link or next UBR hop is missing.
- MW_LINK_NOT_FOUND: the MW link or next MW hop is missing.
- MISSING_TX_HOP: a transmission hop in between is missing or broken.
- VLAN_MISMATCH: the VLAN match is only partial or below the threshold.
- GATEWAY_IP_NOT_FOUND_IN_WIRELINE: the Gateway IP is under no WAN IP.
- L2_TO_AGW_LINK_NOT_FOUND: L2 and AGW are known, but no physical link joins them.
- AGW_TO_CORE_LINK_NOT_FOUND: AGW and Core are known, but no physical link joins them.

## 10.3 All audit flags that can appear on a stitched service

|Flag|When it is raised|
|---|---|
|VLAN_MISMATCH|The best VLAN match is below the threshold (70% by default)|
|NO_TX_NODE|No MW, UBR or FTTH on the site and no MW node with a free port within 100 metres|
|MISSING_TX_HOP|The RAN VLAN disappears on an MW hop in between|
|MISSING_AGW|The Gateway IP is under no WAN IP; Default_AGW is used|
|SUSPECT_NON_LIVE_SERVICE|Another IP of the same service is live on an AGW, but this one is not|
|MISSING_CORE|The Destination Node IP is not in the Core IP Report|
|FREE_INVENTORY_FOUND|An MW port has an IF frequency but no link in the MW Link Report|
|TX_SUGGESTION_FLAG = Y|The link or path is suggested by AI and needs a field check|

# 11 AI Audit Engine of stitching

## 11.1 What the AI Audit Engine does

The AI Audit Engine runs after each stitching pass. It takes every service whose path is incomplete (status Partial or Unresolved), finds the type of gap, looks at the evidence and suggests the missing link with a confidence score. The results are shown in the AI Audit Dashboard next to the stitching report. Suggested links are kept apart from verified hops.

It starts at the last verified hop and repeats until the path reaches the L2 (Access POP) or L3 (AGW). It uses the FTTH Link Report, the Planned Vs Configured Link Report, the Port Report and the Transmission Node Report.

The order: first a link in the FTTH Link Report, then the co-located POP check, then Condition 1, Condition 2, Condition 3 and Condition 4.

## 11.2 Gap types of the AI audit

|Gap type|When|What AI suggests|
|---|---|---|
|MISSING RAN→TX|No MW, UBR or FTTH on the site or within 100 metres|The MW node of the nearest site with a free port that carries the RAN VLAN|
|MISSING TX HOP|The VLAN is not on an MW port in between|Mark the hop as free inventory and compare it with planned links|
|NO L2|No Wireline node with the RAN VLAN after the transmission chain|A Wireline node with the RAN VLAN that is connected to the node with the RAN Gateway IP|
|L2→AGW MISSING|No Wireline link between L2 and AGW|A default cloud connection, flagged for comparison with planning data|
|AGW→CORE ABSENT|No Wireline link from the AGW to the Core site|An IP Cloud connection to the Core node with the Destination Node IP|
|VLAN MISMATCH|The best VLAN match is below 70%|Run again with a 50% threshold, record the partial match and flag it for review|

## 11.3 The four conditions of the AI audit in brief

- **Co-located POP check:** is a Wireline node already on the RAN site? It is then the L2 (CoLoco_AP) or the L3 (CoLoco_AGW).
- **Condition 1 — default L2:** no L2 or L3 is found after MW, UBR or FTTH. Use Default_AP, and Default_AGW if needed.
- **Condition 2 — planning and inventory match:** the link is in the planning data and the ports support it. Create the link.
- **Condition 3 — planning available, inventory doesn't match:** the link is planned, but the VLAN or a free port is missing in the Port Report. Create it from planning and flag it.
- **Condition 4 — planning and inventory both missing:** search by location, first within 6 km, then within 10 km.

## 11.4 Co-located POP: CoLoco_AP and CoLoco_AGW

For each RAN site the AI audit first checks whether a Wireline node is on the same site (Site ID in the Wireline Node Report).

- **CoLoco_AP (co-located Access POP, L2):** the site has a Wireline node, but neither the VLAN nor the Gateway IP matches. The path is RAN site → L2 → L3 (AGW) → Core, so the AGW is searched next.
- **CoLoco_AGW (co-located AGW, L3):** the Gateway IP matches the WAN IP, with or without the VLAN. The path is RAN site → L3 (AGW) → Core.
- **No Wireline node on the site:** go on with FTTH, then Conditions 1 to 4.

## 11.5 Condition 1: default L2 (Default_AP)

Used when no L2 or L3 is found after the MW, UBR or FTTH node:

- The first Wireline node is reached, but its VLAN doesn't match or it has no VLAN entry, or no Wireline node is reached on any path.
- Default_AP is written as L2 (Site ID and Node ID), and the search for the AGW and the Core continues.
- If the AGW is not found either, the path becomes Default_AP → Default_AGW → Core.

Exception: Default_AP is not created when the AGW is found and its Wireline node is Tier T5, CSR or Node Domain CEN, because these nodes are not connected through an Access POP. The real path to the AGW is shown instead. If there is no path, an Unpredicted Cloud link is made from the RAN site to the AGW site, the service stays Partial and the remark is "RAN -AGW Path not Identified".

If this condition doesn't fit, go to Condition 2, 3 or 4.

## 11.6 Condition 2: planning and inventory match

Used when the RAN site has no MW or UBR link in the inventory, but the planning data has one.

1. The site is not in the Wireline Node Report, so it is not directly on Wireline.
2. Look for an MW or UBR node on the site. MW comes first, and UBR is used only if no link can be made with MW.
3. MW: match the RAN VLAN with VLAN TRUNK on ETH, GETH, FETH or SFP ports. UBR: the next MW or Wireline node must carry the VLAN.
4. If no link goes on towards L2 or AGW, check the Planned Vs Configured Link Report. The site must be under Planned HOP Site A or B, and Planned HOP NMS STATUS must be Unmatched. Site IDs are compared by the part before "_" (NAG6494_MH → NAG6494).
5. Find free ports on both sites with the Key ID, and match the VLAN.
6. Compare the TX frequency of one site with the RX frequency of the other. If they don't match, the link is still made, with the remark "Link Identified but Frequency Not Matched."
7. Repeat until a Wireline site is reached.

Example: the planned link NAG6494–M&G1029 shows that the MW node of the RAN site is connected to M&G1029.

## 11.7 Condition 3: planning available but inventory doesn't match

Used when the site is in the Planned Vs Configured Link Report, but the VLAN is not in VLAN TRUNK or no free port is found in the Port Report.

- **Case 1, several far-end sites and no VLAN match:** choose the far-end sites with free ports (Key ID rule). If the VLAN is found further on, create the link with the Node ID "MW Infered" at both ends. If not, go to Condition 4.
- **Case 2, several far-end sites carry the VLAN:** choose the best one by priority: nearest site, then more free ports, then exact VLAN match, then closer to L2 or L3, then active ports. The link gets the status "Multiple far-end site (Site 2) with VLAN Match - Link Created with Best Candidate based on Priority".

When the Port Report can't confirm the link, it is created from the planning data with the remark "Link Created as per Planning; Inventory Mismatch (No VLAN match / No Free Port Found)". The search then goes on to the next site until a Wireline node or AGW is reached.

## 11.8 Condition 4: geo-based mapping, the search by location (6 km, then 10 km)

Used when the RAN site has neither planning data nor port data.

1. Take the latitude and longitude of the RAN site from the RAN IP Report.
2. Find all sites within 6 km. The nearest one with the RAN VLAN in the Port Report wins.
3. If a VLAN matches, create the link and continue to L2 or L3. Remark: "Link Created as per GEO Location Mapping using 6KM radius".
4. If no VLAN matches within 6 km, search again within 10 km. Remark: "Link Created as per GEO Location Mapping using 10KM radius".
5. If nothing matches within 10 km, the site stays Unstitched. Remark: "No Matching VLAN found within 10KM radius (Unstitched)".

|Distance|Priority in the 6 km search|Priority in the 10 km search|
|---|---|---|
|0 to 2 km|High|Very high|
|2 to 4 km|Medium|High|
|4 to 6 km|Low|Medium|
|6 to 8 km|Not searched|Low|
|8 to 10 km|Not searched|Very low|

## 11.9 Port choice in a location-based suggestion

In this order:

1. The VLAN is on a free IF port: create the link with that port, to a free IF port of the RAN site or to an AI-inferred node of the same type.
2. The VLAN is on an ETH, GETH, FETH or SFP port: use a free IF port without a VLAN. If there is none, infer a new MW node and connect it internally to the port with the VLAN.
3. The IF port with the VLAN is busy, and no ETH, GETH, FETH or SFP port carries the VLAN: infer a new MW node and connect it internally to an AI-inferred GETH port.
4. No VLAN match: use any free port as an AI-inferred port and connect it to the Wireline node that carries the RAN VLAN.

## 11.10 Free port rule and Infered_MW

For a RAN to MW or UBR connection, first look for a free SFP, FETH, GETH or ETH port in the inventory. If none is free, a GETH port is assumed for the AI-inferred case. When no free port exists at all, "Infered_MW" is created as the Node ID of that site, with GETH as its default interface. The same rule is used when an MW node connects to an Access POP, AGW or Aggregator.

## 11.11 Key ID: how a free or used port is found

The Key ID shows whether a port of an MW or UBR node is already used. One key is made from the link report and one from the Port Report, and the two are compared:

- **Keys match:** the port is in use.
- **Keys don't match:** the port is free.

Links are created only on free ports. If there is no free port, Condition 4 is used.

|Key|How it is built (joined with "_")|
|---|---|
|Key ID 1 (link report)|NE ID 1, Site 1, Equipment 1 Model, Vendor, cabinet, shelf, slot, index on slot, port of end 1|
|Key ID 2 (link report)|NE ID 2, Site 2, Equipment 2 Model, Vendor, cabinet, shelf, slot, index on slot, port of end 2|
|Port Report Key ID|Site ID, Node ID, Node Type, Manufacturer, cabinet index, shelf index, slot index, index on slot, port index|

If Aggregate Link Detail has a value, it is split at each comma and then at the second underscore, and every port in it also counts as used.

## 11.12 Free inventory audit

Free inventory is an MW node that has a port with an IF frequency (working radio hardware) but no link for that port in the MW Link Report. It is available hardware that could close a missing link.

1. For a site with MISSING RAN→TX or MISSING TX HOP, take all MW sites between the RAN site and the L2.
2. Find their ports with an IF frequency that are not Site 1 or Site 2 in the MW Link Report.
3. Mark them as free inventory and compare them with the planned links.
4. Raise the FREE_INVENTORY_FOUND flag with the MW node ID, site, port, IF frequency, nearest RAN site, distance and planned link.

|Evidence|Confidence of the suggestion|
|---|---|
|Free inventory and a planned link|High, score 75 to 85|
|Free inventory without a planned link|Medium, score 40 to 55|
|Neither|Low, cloud fallback, score 30|

## 11.13 Distance between two sites: Haversine formula

The 100 metre, 6 km and 10 km searches use the Haversine formula. It gives the straight-line distance between two points on the Earth from their latitude and longitude:

- a = sin²(Δlat ÷ 2) + cos(lat1) × cos(lat2) × sin²(Δlon ÷ 2)
- c = 2 × atan2(√a, √(1 − a))
- distance = R × c, where R is the Earth radius, 6,371 km. Angles are in radians (degrees × π ÷ 180).

Example: point A (26.748278, 94.216192) and point B (26.757085, 94.221577) are 1,115.8 metres apart, which is 1.116 km.

The error is up to about 0.3%, because the Earth is not a perfect ball. Vincenty is more exact (about 0.5 mm), and a flat-Earth calculation is good only for very small areas.

# 12 Confidence score and status

## 12.1 How the confidence score is calculated

Every stitched service gets a confidence score from 0 to 100. It is the sum of the points of each part of the path: transmission discovery, transmission links, L2, L3 (AGW) and Core. The score decides the status and which services are audited first.

Example of a full path through MW: RAN → MW with a 100% VLAN match (15) + all MW hops VLAN-verified (10) + VLAN found on the first Wireline node, L2 (25) + Gateway IP and VLAN on the AGW (25) + physical link to the Core (25) = 100.

With an IP Cloud to the Core (20) instead of a physical link, the same path scores 95.

## 12.2 Stitching status and score ranges

|Status|Score|Meaning|
|---|---|---|
|STITCHED (Fully Stitched)|80 to 100|All main parts of the path are found in the inventory with confirmed evidence|
|PARTIAL|70 to 79|Some parts are found, and at least one gap is filled by a cloud or a suggestion|
|SUGGESTED|30 to 69|The path is inferred by AI, TX_SUGGESTION_FLAG is Y, and it needs a field check|
|UNRESOLVED|Below 30|The path can't be traced beyond the last confirmed part|

Unstitched means that no link is found even in the 10 km location search. The linear and error reports use other names: Fully Stitched, "Stitched till L2" (a Partial or Suggested service, so a score of 30 to 79, whose path is found up to the first Access POP or AGW without a suggestion) and "Unstitched" (all the others).

## 12.3 Points for transmission: MW, UBR and FTTH

|Part of the path|Condition|Points|
|---|---|---|
|RAN → MW|100% VLAN match on ETH, GETH or SFP|15|
|RAN → MW|VLAN match by percentage|10|
|RAN → MW|No transmission node, cloud or unresolved|0|
|RAN → UBR|Parent UBR node found|10|
|UBR → MW|VLAN path verified on MW|5|
|RAN → FTTH|FTTH node on the same site|15|
|MW hops|VLAN verified on all hops|10|
|MW hops|All hops continuous, without VLAN check|8|
|MW hops|Hops missing or partial|5|
|UBR link|Complete up to Wireline|5|
|FTTH link|Complete up to Wireline|10|

## 12.4 Points for L2, L3 (AGW) and Core

|Part of the path|Condition|Points|
|---|---|---|
|L2, direct from RAN|VLAN match|50|
|L2, via MW, UBR or FTTH|VLAN found on the first Wireline node|25|
|L3 after an L2|Gateway IP and VLAN, through a Wireline link|25|
|L3 after an L2|Gateway IP only, through a Wireline link|20|
|L3 after an L2|Through an IP Cloud|15|
|L3 direct from RAN, no L2|Gateway IP and VLAN|75|
|L3 direct from RAN, no L2|Gateway IP only|65|
|L3 via MW, UBR or FTTH, after an L2|Gateway IP and VLAN|25|
|L3 via MW, UBR or FTTH, no L2|Gateway IP only|50|
|Core|Physical link to the Core|25|
|Core|IP Cloud match with the Core IP Report|20|

## 12.5 Why a service is Partial or Unresolved and how to improve its stitching score

A service becomes Fully Stitched when its score is 80 or more. The points that are most often lost:

- The VLAN match on the MW port is below 100% (10 instead of 15), or no transmission node is found (0).
- An MW hop is missing or partial (5 instead of 10).
- The AGW is found by Gateway IP only, or is joined through an IP Cloud (20 or 15 instead of 25).
- The AGW or the Core is not found.

To raise the score, correct the data at the source: fill the VLAN and Gateway IP of the RAN IP record, put the RAN VLAN on the MW and Wireline ports, and make sure the MW, UBR, FTTH and Wireline links are in the inventory. The status changes after the next collection and stitching cycle.

# 13 Stitching reports

## 13.1 The three stitching report views

- **Stitching Route Report (horizontal view):** one row for every hop of every service, from the RAN node to the Core, with the A-end, the link and the Z-end.
- **Linear View:** one row for each RAN site, RAN Node ID and technology, with the whole path in one line (sequence 1 to N). It is meant for stitched sites.
- **Error Report View:** one row for each service that is Unstitched or Stitched till L2, with the error category, the last verified point and the suggested path.

## 13.2 Columns of the Stitching Route Report: service and link

|Column|Meaning|Example|
|---|---|---|
|SERVICE ID|Unique ID of the service: service type, source, destination and VLAN. The same on every hop|S1-MME_MRBTS-803158_..._VLAN3713_BestEffort|
|SITE ID|RAN site of the service|KTH3158_MH|
|4G / 5G|Technology|4G|
|PLANE (UP/CP/MP)|Plane type|UP|
|IP ADDRESS|IP address of the RAN service|10.120.214.108|
|GATEWAY IP|Gateway IP of that IP address|10.120.214.110|
|VLAN|VLAN of the RAN service|3713|
|IP (CORE)|IP of the destination Core node|10.1.28.201|
|SEQ NO|Number of the hop, from 1, without gaps|1|
|TYPE|Type of hop: Internal, MW, L2 or L3|Internal (RAN→MW)|
|LINK ID|TXN Link ID of the hop|KTH3158_MH-MG1413_MH-Ceragon_Ethernet|
|Link Configuration|Configuration of the MW or UBR hop|XPIC|

## 13.3 Columns of the Stitching Route Report: A-end and Z-end

The A-end is the start of a hop and the Z-end is its other end. The Z-end of one hop is the A-end of the next one. Each end has these columns:

- SITE ID, LATITUDE, LONGITUDE and DOMAIN (RAN, MW, L2, L3 or CORE)
- NODE ID, NODE NAME, Node Type (model) and Node Manufacturer
- INTERFACE (port name, for example GETH 11/5) and VLAN

Interface Identification logic tells how the connection was found: MAC or VLAN for an internal link, Links or IP Cloud for an external one.

Then come the circuit and result columns: CIRCUIT LABEL (L2), CIRCUIT LABEL (L3), SITE ID (L2), SITE ID (L3), L2_ME_Label, L2_LOC_CODE, L2_PORT_Label, L3_ME_Label, L3_LOC_CODE, L3_PORT_Label, STATUS, SCORE and FLAG.

FLAG is Y when a rule failed, the status is not Stitched or the score is low, otherwise N. Port Type is no longer a separate column. It is part of the interface name.

## 13.4 Example of a stitched path, hop by hop

Service S1-MME_MRBTS-803158, 4G, RAN site KTH3158_MH, VLAN 3713, status Stitched, score 95:

1. Internal (RAN→MW): MH_ZQ_T_KTH3158 GETH 11/5 → KTH3158 GETH 2/5
2. MW radio link, hop 1: KTH3158 → MG1413-1
3. MW radio link, hop 2: MG1413-1 → MG1413-3
4. MW radio link, hop 3 to the POP: MG1413-3 → MA1634-4
5. Internal (MW→L2): MA1634-4 → the Wireline node at site PNCR01_GJ
6. L2 circuit (L2→Aggregator Router): CEN_Router_PNCR01 → Aggregator_Router_HBIK11
7. L3 circuit (Aggregator Router→Core): Aggregator_Router_HBIK11 → SGW_Node_12

L2 circuit label: BCLJ-T144587_4G_HVPLS_PNCR01. L3 circuit label: BCLJ-ML3-11-502.

## 13.5 Columns of the Linear View

One row for each RAN site, RAN Node ID and technology. Several values of a node are separated by "|".

|Column|Meaning|
|---|---|
|RAN Site, RAN Node ID, Technology|The RAN node of the row|
|Service Plane|Planes of that technology, for example ABIS|
|RAN Frequency Band, RAN Node Bandwidth|Bands and bandwidth, for example 2300 and 10|
|Service ID|Services of the node. Services with the same path share a row, others get a new row|
|Source IP Address, Source VLAN, Source GW IP|IP, VLAN and gateway of the service|
|L2 Circuit Label, L3 Circuit Label|Circuit labels of the path|
|Last Mile|Type of the first node after the RAN node, for example MW or UBR. It is POP when that node is an Access POP or AGW|
|PCM Path|Sites from the RAN site to the first Access POP or AGW, joined with "/"|
|L2 POP|The first Access POP or AGW site on the path|
|Stitching Status|Fully Stitched, Stitched till L2 or Unstitched|
|Error Category|The reason, for unstitched cases|

After these come the hops, Seq 1 to Seq N. Each has the A-End and Z-End site, node ID, node name, domain, manufacturer and interface, and the Hop Configuration (for MW and UBR for example 2+0 XPIC or 1+0, otherwise the two node types, for example AGW-Core).

## 13.6 Columns of the Error Report View

The Error Report View has 32 columns:

- **Service:** RAN Site, RAN Node ID, RAN Node Running Band, RAN Config. Bandwidth, Service ID, Technology, Service Plane, Source IP Address, Source VLAN, Source GW IP, L2 Circuit Label, L3 Circuit Label.
- **Path:** Last Mile, PCM Path, L2 POP, AGW Site, AGW Node, Stitching Status.
- **Error:** Error Category (the code, for example NO_VLAN_ON_MW_PORT) and Error Remark (the reason in words).
- **Verified part:** Available Path, Available Domain Chain, Last Verified Site, Last Verified Node ID, Last Verified Node Name, Source Status.
- **Suggestion:** AI/TX Suggestion Flag, Suggested Domain, Suggested Path, Suggested L2 POP, Match Basis, Reference Service ID.

Available Path is the part of the path verified before the break. Last Verified Site is the last site that was reached before the error. Match Basis tells which rule chose the comparable service: same RAN Site and Technology, same RAN Node ID, or none.

# 14 Stitching KPIs and planned improvements

## 14.1 Data quality KPIs of stitching: coverage, TX discovery rate, VLAN match rate and others

The KPIs are worked out for each circle in every cycle.

|KPI|Formula|Target|Alert|
|---|---|---|---|
|Stitching Coverage %|Stitched services ÷ total RAN IPs × 100|85% or more|Below 70%|
|TX Discovery Rate|Services with confirmed transmission ÷ total × 100|90% or more|Below 75%|
|VLAN Match Rate|Services with 70% or more match ÷ total × 100|95% or more|Below 85%|
|L2 Resolution Rate|Services with confirmed L2 ÷ total × 100|88% or more|Below 75%|
|Cloud Connection Rate|Services using IP Cloud ÷ total × 100|10% or less|Above 25%|
|Free Inventory Detected|MW nodes with an IF frequency and no link|Weekly trend|Above 5% of MW nodes|
|Audit Flag Resolution Rate|Flags cleared ÷ flags raised in 30 days × 100|80% or more|Below 60%|
|Average Confidence Score|Sum of scores ÷ total services|78 or more|Below 65|

## 14.2 Planned improvements that are not built yet

These ideas are proposed and wait for confirmation:

- Auto-healing (recommended): turn AI-suggested links into draft link records in NETIQ after free inventory and planning data confirm them. It would save about 60% of the manual work for audited gaps.
- Multi-circle dashboard (recommended): stitching coverage % of every circle in one view.
- Planning link comparison (recommended): compare planned links with confirmed links to find missing deployments.
- REST API (optional): NETIQ has no REST API for the stitching results today. It would give them to OSS/BSS systems.
- Historical comparison (optional): compare two stitching runs to see new gaps, solved links and changed scores.
- Mobile app view (nice to have): a simple map and service status for field engineers.

# 15 Stitching terms and common differences

## 15.1 Differences that are often asked

- **L2 and L3:** L2 is the Access POP, the first Wireline node that carries only the RAN VLAN. L3 is the AGW, the Aggregation Gateway that has the RAN Gateway IP under WAN IP.
- **Partial and Suggested:** Partial (70 to 79) has most of the path confirmed and one gap filled. Suggested (30 to 69) is a path inferred by AI that needs a field check.
- **Suggested and Unresolved:** Suggested has a proposed path. Unresolved (below 30) can't be traced beyond the last confirmed part.
- **Internal and external link:** an internal link joins two nodes on the same site, an external link joins two different sites.
- **Physical and cloud connection:** a physical connection is in the link report (solid line). A cloud connection is logical, because no link is found (dashed line).
- **Default_AP and Default_AGW:** placeholders for a missing L2 and a missing L3.
- **A-end and Z-end:** the start and the end of one hop.
- **Error Report and AI audit:** the Error Report lists what failed, before the AI audit. The AI audit then suggests the missing links.

# 16 Meaning of each stitching error category and flag

## 16.1 NO_TX_NODE

NO_TX_NODE is a stitching error category. No MW, UBR, FTTH or co-located Wireline node is found on the RAN site, and no MW node with a free port qualifies within 100 metres. The service then has no transmission parent, and the L2 is searched by Gateway IP only.

Where to check: Transmission Node Report and FTTH Node Report for the site.

## 16.2 NO_VLAN_ON_MW_PORT

NO_VLAN_ON_MW_PORT is a stitching error category. The RAN service VLAN is not on the chosen parent MW port, or not on an MW port in between.

Where to check: VLAN in the RAN IP Report and VLAN TRUNK in the Port Report.

## 16.3 NO_VLAN_ON_WIRELINE_SITE

NO_VLAN_ON_WIRELINE_SITE is a stitching error category. The RAN service VLAN is not present on the Wireline site that was reached.

Where to check: VLAN ID of that site in the Wireline IP_VLAN Report.

## 16.4 VLAN_MISMATCH

VLAN_MISMATCH is a stitching error category. Only some of the RAN VLANs match, or the VLAN match % is below the threshold (70% by default). The AI audit runs the check again with 50% and marks it for review.

Where to check: VLAN in the RAN IP Report and VLAN TRUNK in the Port Report.

## 16.5 MISSING_TX_HOP

MISSING_TX_HOP is a stitching error category. A transmission hop in between is missing, broken or can't be checked, for example the RAN VLAN disappears on an MW hop. The search continues from the last confirmed hop.

Where to check: MW Link Report and VLAN TRUNK in the Port Report.

## 16.6 MW_LINK_NOT_FOUND

MW_LINK_NOT_FOUND is a stitching error category. The needed MW link, or the next MW hop, is not in the MW Link Report.

Where to check: MW Link Report.

## 16.7 UBR_LINK_NOT_FOUND

UBR_LINK_NOT_FOUND is a stitching error category. The needed UBR link, or the next UBR hop, is not in the UBR Link Report.

Where to check: UBR Link Report.

## 16.8 MW_CHAIN_NO_WIRELINE

MW_CHAIN_NO_WIRELINE is a stitching error category. The MW hop chain never reaches a site that is in the Wireline Node Report.

Where to check: MW Link Report and Wireline Node Report.

## 16.9 UBR_CHAIN_NO_WIRELINE

UBR_CHAIN_NO_WIRELINE is a stitching error category. The UBR hop chain never reaches a site with a Wireline node.

Where to check: UBR Link Report and Wireline Node Report.

## 16.10 FTTH_CHAIN_NO_WIRELINE

FTTH_CHAIN_NO_WIRELINE is a stitching error category. The FTTH hop chain ends, or loops, before it reaches a site with a Wireline node.

Where to check: FTTH Link Report and Wireline Node Report.

## 16.11 NO_L2_L3_REACHED

NO_L2_L3_REACHED is a stitching error category. The stitched path reaches neither an Access POP (L2) nor an AGW (L3).

Where to check: Link reports of the path and the Wireline Node Report.

## 16.12 GATEWAY_IP_NOT_FOUND_IN_WIRELINE

GATEWAY_IP_NOT_FOUND_IN_WIRELINE is a stitching error category. The Gateway IP of the RAN service is not found under WAN IP in the Wireline IP_VLAN Report, so the AGW can't be identified.

Where to check: Gateway IP in the RAN IP Report and WAN IP in the Wireline IP_VLAN Report.

## 16.13 MISSING_AGW

MISSING_AGW is a stitching error category. No valid AGW (L3) is found with the Gateway IP / WAN IP and VLAN of the service. Default_AGW is shown as a placeholder and the AGW stays unresolved until the audit.

Where to check: WAN IP and VLAN ID in the Wireline IP_VLAN Report.

## 16.14 MISSING_CORE

MISSING_CORE is a stitching error category. No Core or NMS destination is found for the plane of the service, because the Destination Node IP is not in the Core IP Report.

Where to check: Core IP Report.

## 16.15 L2_TO_AGW_LINK_NOT_FOUND

L2_TO_AGW_LINK_NOT_FOUND is a stitching error category. The L2 and the AGW are both found, but no physical Wireline link is between them. A default cloud connection may be used.

Where to check: Wireline Link Report.

## 16.16 AGW_TO_CORE_LINK_NOT_FOUND

AGW_TO_CORE_LINK_NOT_FOUND is a stitching error category. The AGW and the Core are both found, but no physical Wireline link is between them. An IP Cloud connection may be used.

Where to check: Wireline Link Report.

## 16.17 BLANK_GATEWAY_AND_VLAN

BLANK_GATEWAY_AND_VLAN is a stitching error category. The Gateway IP and the VLAN are both blank in the RAN IP record of the service. Neither the MW port and L2 nor the AGW can be matched.

Where to check: Gateway IP and VLAN in the RAN IP Report.

## 16.18 BLANK_GATEWAY_IP

BLANK_GATEWAY_IP is a stitching error category. The Gateway IP is blank, while the VLAN or other service details are available. The AGW can't be identified without it.

Where to check: Gateway IP in the RAN IP Report.

## 16.19 BLANK_VLAN

BLANK_VLAN is a stitching error category. The VLAN is blank, while the Gateway IP or other service details are available. The MW port and the L2 can't be matched without it.

Where to check: VLAN in the RAN IP Report.

## 16.20 SUSPECT_NON_LIVE_SERVICE

Audit flag. Another IP or IP version of the same RAN node, technology and plane is live on an AGW, but this IP has no live gateway configuration. The service stays UNRESOLVED, and the other AGW is shown only as a reference.

## 16.21 FREE_INVENTORY_FOUND

Audit flag. An MW node has a port with an IF frequency (radio hardware is present), but the MW Link Report has no link for that port. This hardware could close a missing link.

## 16.22 TX_SUGGESTION_FLAG

TX_SUGGESTION_FLAG = Y means the link or path is suggested by AI and is not confirmed in the inventory. It needs a field check. N means it is not a suggestion.

## 16.23 PROXIMITY_100M

SUGGESTION_METHOD = PROXIMITY_100M means the MW node was suggested because it is within 100 metres of a RAN site that has no transmission node of its own, and it has a free port with a RAN VLAN.

# 17 Stitching words explained

## 17.1 AGW (Aggregation Gateway, Aggregator, L3)

AGW is the Aggregation Gateway, also called Aggregator or L3 POP. It is the Wireline router that has the Gateway IP of the RAN service under WAN IP. In a stitched path it comes after the L2 (Access POP) and before the Core.

## 17.2 L2, Access POP and POP

POP is a Point of Presence, a site with Wireline equipment. The Access POP (AP, L2) is the first Wireline node of the path that carries the RAN VLAN but not the RAN Gateway IP.

## 17.3 Default_AGW

Default_AGW is a placeholder name for the AGW (Site ID and Node ID) when the Gateway IP is on no Wireline node, so no real AGW is found. The MISSING_AGW flag is raised with it.

## 17.4 Default_AP

Default_AP is a placeholder name for the L2 (Access POP) when no matching Wireline node is found on the MW, UBR or FTTH path. It lets the path continue to the AGW and the Core. It is not used when the AGW node is Tier T5, CSR or Node Domain CEN.

## 17.5 Reference AGW

Reference AGW is the AGW found for another IP of the same RAN node, technology and plane. It is shown only as a hint. It doesn't confirm the path of the unmatched IP.

## 17.6 IP Cloud and default cloud connection

An IP Cloud (cloud connection) is a logical connection between two nodes that are both known, when no physical Wireline link is found between them, for example L2 → AGW or AGW → Core. It is drawn as a dashed line. A cloud gets fewer points than a physical link: L2 → AGW 15 instead of 25, and AGW → Core 20 instead of 25.

## 17.7 Unpredicted Cloud

An Unpredicted Cloud is a link drawn from the RAN site straight to the AGW site when the AGW is known (Tier T5, CSR or CEN node) but no MW, UBR, FTTH or AI-suggested path to it is found.

## 17.8 CoLoco_AP

CoLoco_AP is a co-located Access POP: a Wireline node on the same site as the RAN node, where neither the VLAN nor the Gateway IP matches. It is taken as the L2, and the AGW is searched next.

## 17.9 CoLoco_AGW

CoLoco_AGW is a co-located AGW (L3): a Wireline node on the same site as the RAN node whose WAN IP matches the RAN Gateway IP. The path goes directly to the Core from there.

## 17.10 Infered_MW

Infered_MW is the Node ID given to an MW node that AI assumes on a site when no free SFP, FETH, GETH or ETH port exists for the internal connection. Its default interface is GETH.

## 17.11 RAN cascade

A RAN cascade is a chain of RAN nodes on the same site: one RAN node reaches transmission through another one, for example RAN A → RAN B → MW. The chain comes from the RAN Cascade Report. Only the last RAN node connects to transmission.

## 17.12 VLAN group and VLAN match %

The VLAN group is all VLANs of a RAN site for one technology. VLAN match % is the share of these VLANs that an MW port also carries. The port with the highest % is chosen.

## 17.13 VLAN TRUNK

VLAN TRUNK is the column of the Port Report with the list of VLANs an MW port carries. Stitching compares it with the VLANs of the RAN service.

## 17.14 WAN IP

WAN IP is the IP address of a Wireline interface in the Wireline IP_VLAN Report. Stitching compares it with the RAN Gateway IP. The node that has it is the AGW (L3). Several WAN IPs are separated by commas, and each one is compared.

## 17.15 Gateway IP (GW IP)

The Gateway IP is the next IP address a RAN service uses to leave its site. It comes from the RAN IP Report and is different for each plane. Stitching uses it to find the AGW (L3).

## 17.16 SVLAN and L2VPNID_Name

Both are columns of the Wireline IP_VLAN Report. SVLAN is the outer service VLAN and L2VPNID_Name is the name of the L2VPN service. They are used in the fallback rule for the L3 circuit label.

## 17.17 UPLANE (user plane, UP)

UPLANE is the user plane. It carries customer traffic. The service type is S1-U in 4G, N3 in 5G and IUB in 3G. It ends at the SGW (4G) or UPF (5G).

## 17.18 CPLANE (control plane, CP)

CPLANE is the control plane. It carries signalling. The service type is S1-MME in 4G and N2 in 5G. It ends at the MME (4G) or AMF (5G).

## 17.19 MPLANE and BTSMPLANE (management plane, MP)

MPLANE is the management plane. It carries operation and maintenance (OAM) traffic. BTSMPLANE is the management plane of a 2G BTS. The service type is OAM in 2G, 4G and 5G and MUB in 3G. It ends at the EMS/NMS, not at a Core node.

## 17.20 ABIS

ABIS is the 2G service between the BTS and the BSC. In stitching it is both the plane and the service type of 2G.

## 17.21 SGW, MME, UPF and AMF (Core nodes)

These are Core nodes. SGW (4G) and UPF (5G) receive the user plane. MME (4G) and AMF (5G) receive the control plane.

## 17.22 EMS / NMS

The EMS or NMS is the management system of the network elements. It is the end of the path for management plane services.

## 17.23 TXN Link ID

The TXN Link ID is the name of one connection (hop) in the stitching report. For MW it is the Link ID, for UBR the Transmission Link ID, and for a link inside a site it is built from the two node names and ports.

## 17.24 Hop, A-end and Z-end

A hop is one connection between two nodes of the path. The A-end is its start and the Z-end is its other end. The Z-end of one hop is the A-end of the next one.

## 17.25 PCM Path

PCM Path is the list of sites from the RAN site to the first Access POP or AGW, joined with "/", for example BHAOU-02_BR/BHKKT-04_BR. If the RAN site connects directly to the POP, it shows only the RAN site.

## 17.26 Last Mile

Last Mile is the type of the first node directly after the RAN node, for example MW or UBR. It is POP when that node is an Access POP or AGW.

## 17.27 L2 POP column

L2 POP is the first Access POP or AGW site that the path reaches from the RAN site. Default_AP is not shown there.

## 17.28 IDU, ONT and OLT

IDU is the indoor unit of an MW node. ONT is the FTTH device on the RAN site. OLT is the FTTH device at the other end of the fibre.

## 17.29 Port types: ETH, FETH, GETH, SFP and IF

ETH, FETH, GETH and SFP are the Ethernet ports, where RAN, MW and Wireline nodes are connected inside a site. An IF port is the radio port of an MW node, used for the link to another site.

## 17.30 Link or hop configuration (XPIC, 1+0, 2+0)

It is the configuration of an MW or UBR link, for example 1+0, 2+0 XPIC or XPIC+DC. For the other hops the report shows the two node types, for example RAN-AGW.

## 17.31 Free inventory

Free inventory is an MW node with a port that has an IF frequency but no link in the MW Link Report. The hardware is there but not connected, so it can be suggested for a missing link.

## 17.32 Key ID

The Key ID is a key made from node, site, model, vendor, slot and port. One is made from the link report and one from the Port Report. If they match, the port is in use. If they don't match, the port is free.

## 17.33 Fully Stitched (STITCHED)

A service is Fully Stitched when its score is 80 or more. All main parts of the path are found in the inventory with confirmed evidence.

## 17.34 Partial

A service is Partial when its score is 70 to 79. Some parts of the path are found, and at least one gap is filled by a cloud connection or a suggestion.

## 17.35 Suggested

A service is Suggested when its score is 30 to 69. The path is inferred by AI, TX_SUGGESTION_FLAG is Y, and it needs a field check. A suggested link is kept apart from the verified links. NETIQ doesn't create it automatically in the inventory; turning suggestions into draft link records is only a planned improvement.

## 17.36 Unresolved

A service is Unresolved when its score is below 30. The path can't be traced beyond the last confirmed part.

## 17.37 Unstitched and Stitched till L2

These are the names in the linear and error reports. Stitched till L2: a Partial or Suggested service, so a score of 30 to 79, whose path is found up to the first Access POP or AGW without a suggestion, but not further. Unstitched: all other services that are not fully stitched. The path decides between the two, not the score.

## 17.38 Stitch % (stitching coverage)

Stitch % is the share of services or sites that are fully stitched. The target for services is 85% or more, and an alert is raised below 70%.

## 17.39 Case A, Case B, Case C and Case D

Case A, Case B and Case C are the three results of the L2 / L3 classification on the first Wireline node of the path. Case A: the Gateway IP is found there, so the node is the AGW (L3). Case B: only the VLAN is found, so the node is the L2 (Access POP) and the AGW is searched next. Case C: neither is found, so another Wireline node is tried, and after that the case goes to the AI audit. Case D is the same-service check: another IP of the same RAN node, technology and plane is already on an AGW, and that AGW is only a reference.

## 17.40 Tier T5, CSR and CEN nodes

Tier T5, CSR and CEN are kinds of Wireline nodes, given by the Tier and the Node Domain of the Wireline Node Report. They are not connected through an Access POP. So when the AGW is found on such a node, Default_AP is not created: the real path to the AGW is shown, or an Unpredicted Cloud if no path is found.

## 17.41 S1-U, S1-MME, N3, N2, IUB, MUB and OAM (service types)

These are the service types (interfaces) of a RAN service. S1-U is the 4G user plane, and it ends at the SGW. S1-MME is the 4G control plane, and it ends at the MME. N3 is the 5G user plane, and it ends at the UPF. N2 is the 5G control plane, and it ends at the AMF. IUB is the 3G user plane. OAM traffic (operation and maintenance) and MUB are the management plane, and they end at the EMS/NMS, not at the Core.

## 17.42 Service entity, service key and Service ID

A service entity is one IP address record of the RAN IP Report: one RAN node, one technology, one plane and one IP address. Its service key is RAN_Node_ID : Technology : Plane Type : IP_Address, for example MRBTS-90550:4G:UP:100.120.0.90. The Service ID in the report is made of the service type, the source, the destination and the VLAN, for example S1-MME_MRBTS-803158_..._VLAN3713_BestEffort. It is the same on every hop of the service.

## 17.43 Match Basis

Match Basis is a column of the Error Report View. It tells which rule chose the comparable service that a suggestion is copied from: same RAN Site and Technology, same RAN Node ID, or none. The comparable service itself is in the column Reference Service ID. Match Basis is not the VLAN group match.

## 17.44 Available Path and Available Domain Chain

Available Path is the part of the path that was verified before the break. Available Domain Chain is the list of domains on that part.

## 17.45 Last Verified Site and Last Verified Node

Last Verified Site is the last site that was reached before the error. Last Verified Node ID and Last Verified Node Name are the node at that point.
