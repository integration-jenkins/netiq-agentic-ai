# 1 Purpose

This document explains the Microwave (MW) and UBR reports and their parameters.

For every report, it describes what the report is used for and explains each parameter, including what the parameter represents, where its information comes from, how it is derived and why it is important for network operations.

The document covers Microwave and UBR network elements, equipment, boards, shelf, slots, ports, links, VLANs, IP addresses, MAC addresses and other network-related attributes.

Parameter names and parsing rules should be verified against the applicable MW/UBR requirements and vendor dump formats. The Use and Impact descriptions are explanatory content prepared for the NETIQ Agentic AI tool and are subject to review

# 2 MW and UBR reports (Transmission domain)

Transmission is the backhaul that carries site traffic over radio links. Licensed microwave (MW) links come from Ceragon, Huawei, Aviat, Ericsson and Nokia equipment and work in licensed bands (for example 7, 13, 15, 18, 23 GHz and 80 GHz E-band). Unlicensed band radio (UBR) links come from Cambium and Radwin equipment and work mainly in the licence-exempt 5 GHz band. The reports cover nodes, sites, hardware, transceivers, ports, VLANs, IP addresses and links. MW and UBR reports carry the same kind of information, but UBR has no VLAN report.

## 2.1 Node and site reports

### 2.1.1 MW Node Report

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

What the report is: A Node Report in Microwave (MW) contains information about all Microwave network devices (nodes) installed across different telecom sites.

In simple words, a Node is a network device that sends, receives or forwards data between different network locations.

In a Microwave network, nodes are installed at telecom sites and communicate with other nodes through Microwave links.

The Node Report provides basic information about each device, including its name, ID, IP address, location, manufacturer, model and management system details.

Network impact: A node missing from the NMS, or with a wrong name or Site ID, breaks backhaul visibility and link matching for every site behind it.

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Telecom geographical operating region, such as DL, MH, GJ, WB, etc.|To identify which telecom circle the equipment belongs to and generate circle-wise reports.|
|NODE ID|NETIQ ID of the network element, built from its management IP address and circle, for example 10.204.200.75_BR or 2401:4900:4c:c494:0:750:0:444_BR.|To uniquely identify equipment and avoid confusion between devices with similar names.|
|NODE NAME|Name of the node as configured in the NMS, usually the site code without the hyphen, for example BHDPA01.|To identify and recognize the equipment in inventory and network reports.|
|NODE TYPE|Equipment model of the microwave node, for example Ceragon IP-20C, IP-20S, IP-20N 1RU / 2RU, IP-20G, IP-50CX, IP-50E, IP-50EX or FibeAir IP-10G; Huawei, Aviat and other vendors report their own models.|To identify the function and role of the equipment in the network.|
|MANUFACTURER|Company that manufactured the equipment: Ceragon, Huawei, Aviat, Ericsson or Nokia, depending on the circle (all MW nodes in Bihar are Ceragon).|To identify vendor-specific equipment and apply the correct parsing and validation logic.|
|NODE IP ADDRESS|Management IP address of the node (IPv4 or IPv6), used by the NMS to reach it.|To communicate with, monitor, access and manage the equipment over an IP network.|
|NODE MAC ADDRESS|Layer 2 hardware (MAC) address of the node. Not reported by Ceragon NetMaster in the current data, so it is empty for MW nodes.|To identify equipment or interfaces at the Ethernet/MAC layer and support connectivity and link mapping.|
|SITE ID|Unique identifier assigned to the physical telecom site where equipment is installed.|To associate multiple network elements with the same physical location.|
|SW VERSION|Software or firmware version running on the node. Empty for Ceragon MW nodes in the current data.|To track software releases, identify outdated versions and troubleshoot software-related issues.|
|HW VERSION|Hardware version or revision of the node. Empty for Ceragon MW nodes in the current data.|To identify hardware revisions, check compatibility and support maintenance activities.|
|NODE CATEGORY|Transmission domain of the node: MW for microwave or UBR for unlicensed band radio.|To separate MW and UBR nodes in reports, filters and audits.|
|EMS/NMS IP|IP address of the EMS/NMS server responsible for managing the network equipment.|To identify the management system associated with the node.|
|EMS/NMS NAME|Name of the NMS instance that manages the node, for example Ceragon_Netmaster_BH1 to BH5 in Bihar.|To identify which management platform or system is responsible for monitoring and controlling the node.|

### 2.1.2 MW Site Report

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

What the report is: A Site Report helps us maintain and validate telecom site information, including its identification, geographical location, domain, category and associated management system.

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|Circle|Telecom region or state where the site is located.|To identify the geographical region of the site.|
|Site ID|A unique identification number assigned to a telecom site.|To uniquely identify and track each site in the network.|
|Domain|Network domain or group to which the site belongs.|To categorize the site based on its network domain.|
|Site Category|Classification of the site based on its purpose or type, such as Main Site, Hub Site or Remote Site.|To understand the role and importance of the site in the network.|
|Latitude|Geographic coordinate that identifies the north-south position of a site.|To identify the exact geographical position of the site on a map.|
|Longitude|Geographic coordinate that identifies the east-west position of a site.|To locate the site accurately on a map.|
|Location Source|Source from which the site's geographical location details were collected.|To identify where the latitude and longitude information came from and verify its reliability.|
|NMS IP|IP address of the Network Management System associated with the site.|To identify the management system used to monitor the network site.|
|NMS Name|Name of the Network Management System associated with the site.|To identify which management system manages the site.|

### 2.1.3 UBR Node Report

Vendor / technology: Cambium, Radwin / UBR (unlicensed band radio)

What is UBR?

UBR stands for Unlicensed Band Radio. It is a point-to-point (PTP) or point-to-multipoint (PTMP) radio that works in the licence-exempt 5 GHz band and is used for short backhaul links where licensed microwave is not planned. Typical equipment is Cambium (PTP / ePMP series) and Radwin.

UBR Node Report is a telecom network inventory report that contains information about individual UBR (Unlicensed Band Radio) network devices installed at different telecom sites.

In simple words, UBR Node Report tells us which network devices are installed, where they are located, who manufactured them, what type of equipment they are, and how they are managed through the NMS.

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Telecom region or state where the network device is installed.|To identify the geographical region of the device.|
|NODE ID|NETIQ ID of the UBR radio, built from its management IP address and circle, for example 2401:4900:4c:c494:0:1206:0:143_BR.|To uniquely identify and track every node in the network.|
|NODE NAME|Name of the UBR radio as configured in the NMS, for example BHUBRBHARR49 (UBR + site code).|To easily recognize the device in reports and network systems.|
|NODE TYPE|Radio model: Cambium ePMP Force 400C, ePMP Force 300-25 or PTP 550E, or Radwin RW2000-Alpha INT.|To identify the type of equipment installed and classify the node.|
|MANUFACTURER|Company that manufactured the UBR equipment: Cambium or Radwin.|To identify the equipment vendor and apply vendor-specific validation logic.|
|NODE IP ADDRESS|Management IP address of the UBR radio (mostly IPv6), used by the NMS to reach it.|To identify and communicate with the device over the network.|
|NODE MAC ADDRESS|Layer 2 hardware (MAC) address of the radio. Filled for UBR radios.|To identify the device at the network hardware level and verify its MAC details.|
|SITE ID|Unique identification number assigned to the physical telecom site.|To identify the location where the network device is installed.|
|SW VERSION|Software version running on the radio, for example 5.11.2 or 4.8.1 (Cambium ePMP).|To track the installed software version and verify whether it is updated.|
|HW VERSION|Hardware description of the radio, for example "5 GHz Force 400C Radio (ROW)" or "5 GHz PTP 550E Connectorized Radio".|To identify the hardware model or revision for inventory and compatibility checks.|
|NODE CATEGORY|Transmission domain of the node: UBR.|To categorize nodes and understand their purpose in the network.|
|EMS/NMS IP|IP address of the Element Management System or Network Management System associated with the device.|To identify the management system used to monitor and manage the node.|
|EMS/NMS NAME|Name of the NMS that manages the radio, for example Cambium-BH or Radwin-Manesar.|To identify which management system manages the device.|

### 2.1.4 UBR Site Report

Vendor / technology: Cambium, Radwin / UBR (unlicensed band radio)

A UBR Site Report contains information about the physical locations where UBR network equipment is installed, including site identification, domain, geographical coordinates and NMS details.

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|Circle|Telecom region or state where the UBR equipment or site is located.|To identify the geographical region of the site.|
|Site ID|Unique identification number assigned to a telecom site.|To uniquely identify and track each UBR site.|
|Domain|Network domain or group to which the site belongs.|To categorize the site based on its network domain.|
|Site Category|Classification of the site based on its purpose or type.|To understand the role and category of the UBR site.|
|Latitude|Geographic coordinate that identifies the north-south position of the site.|To locate the UBR site on a geographical map.|
|Longitude|Geographic coordinate that identifies the east-west position of the site.|To identify the exact geographical location of the site.|
|Location Source|Source from which the geographical location details were collected.|To identify where the latitude and longitude information came from and verify its reliability.|
|NMS IP|IP address of the Network Management System associated with the UBR site.|To identify the management system used to monitor the network equipment.|
|NMS Name|Name of the Network Management System associated with the site.|To identify which management system manages the UBR equipment.|

## 2.2 Hardware reports

### 2.2.1 MW Board Report

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

What is Board Report- A Board Report in Microwave (MW) contains information about the hardware boards installed inside Microwave network equipment.

In simple words, a Board is a hardware component installed inside a network device that performs a specific function, such as processing signals, managing communication, handling Ethernet traffic or connecting different network components.

A Microwave device can contain multiple boards, and each board performs a particular task.

Network impact: A missing radio (modem / IF) board means the link on that board cannot be built or counted; a board added only from a static sheet may not physically exist in the node.

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Geographical telecom circle where the equipment is installed.|To generate circle-wise inventory reports.|
|NODE ID|Unique identification number of the network element.|To identify the equipment uniquely.|
|NODE NAME|Name assigned to the network element.|To recognize the equipment in inventory.|
|NODE TYPE|Type of microwave equipment, such as IDU, ODU or all-outdoor radio.|To identify the equipment's network role.|
|CABINET NAME|Name or identifier assigned to the physical equipment cabinet.|To identify the cabinet containing hardware components.|
|CABINET SERIAL NUMBER|Unique serial number assigned to the cabinet by the manufacturer.|For hardware identification, maintenance and asset tracking.|
|CABINET PRODUCT NUMBER|Manufacturer's product or part number of the cabinet.|To identify the cabinet model and specifications.|
|CABINET INDEX|Index or sequence number assigned to a cabinet within a node or equipment configuration.|To distinguish multiple cabinets associated with the same node.|
|SHELF NAME|Name or identifier assigned to the shelf.|To identify a particular shelf within the cabinet.|
|SHELF NUMBER|Number assigned to the shelf.|To distinguish multiple shelves in the same cabinet.|
|SHELF PRODUCT NAME|Product or model name of the shelf.|To identify the shelf type and supported hardware.|
|SHELF SERIAL NUMBER|Unique serial number of the shelf.|For tracking and identifying the physical shelf.|
|SLOT INDEX|Position or index of a slot within the shelf.|To identify where a board is installed.|
|INDEX ON SLOT|Additional index identifying a board or component within a particular slot.|To distinguish multiple indexed components associated with a slot, where supported.|
|BOARD NAME|Name of the installed board or card, for example a radio / modem (IF) board, Ethernet or TDM interface board, control (main) board or power board.|To identify the board's function, such as control, power, uplink or interface.|
|BOARD PRODUCT CODE|Manufacturer-specific product code or part number of the board.|To identify the exact board model and specifications.|
|BOARD SERIAL NUMBER|Unique serial number assigned to the physical board.|For hardware tracking, replacement and maintenance.|
|MANUFACTURER|Company that manufactured the equipment or board.|To identify vendor-specific hardware.|
|HW VERSION|Hardware revision or version of the board/equipment.|To identify hardware compatibility and revisions.|
|SW VERSION|Software or firmware version running on the equipment or board.|To track software releases and troubleshoot issues.|
|EMS IP|IP address of the Element Management System managing the equipment.|To identify the management server.|
|EMS NAME|Name of the EMS system.|To identify which management platform manages the node.|
|SITE ID|Unique identifier of the physical telecom site.|To associate equipment with its installation location.|
|SUPPORTED TECHNOLOGY|Technology supported by the equipment or board (MW for microwave).|To understand the services and network technologies supported by the hardware.|
|BOARD DISCOVERY SOURCE|Where the board information came from: the NMS / EMS dump, or a static sheet where the NMS does not report the board.|To show whether the board was discovered from the network or added manually; boards from a static sheet should be verified on site.|

### 2.2.2 MW Transceiver Report

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

What the report is: A Transceiver Report contains information about the transceiver modules installed in network equipment.

In simple words, a Transceiver is a small hardware component used to send and receive data signals between network devices through optical fibre or electrical connections.

For example, optical transceivers are used in telecom equipment to transmit and receive data over fibre connections.

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Telecom region or state where the network equipment is installed.|To identify the geographical region of the equipment.|
|NODE ID|Unique identification number assigned to a network device.|To identify the device in which the transceiver is installed.|
|NODE NAME|Name assigned to the network device.|To easily recognize the network equipment.|
|SITE ID|Unique identification number of the physical site.|To identify the location where the transceiver is installed.|
|CABINET INDEX|Number used to identify a particular cabinet in the equipment setup.|To locate the cabinet containing the transceiver.|
|SHELF INDEX|Number used to identify a particular shelf inside the cabinet.|To identify the exact shelf where the transceiver is installed.|
|SLOT INDEX|Number used to identify a particular slot inside the shelf.|To locate the slot containing the board or module.|
|INDEX ON SLOT|Number used to identify a particular position or component within a slot.|To identify the exact position associated with the transceiver.|
|PORT INDEX|Number used to identify a particular port on the equipment.|To identify the port in which the transceiver is connected.|
|TRANSCEIVER TYPE|Type or model of the transceiver module, such as SFP.|To identify the type of transceiver installed and its supported capabilities.|
|TRANSMISSION TYPE|Type of signal transmission supported, such as Optical or Electrical.|To understand how data signals are transmitted through the transceiver.|
|MANUFACTURING|Manufacturing-related information associated with the transceiver.|To maintain manufacturing details of the hardware component.|
|SERIAL NUMBER|Unique identification number assigned to an individual transceiver.|To track and identify a specific transceiver.|
|PART NUMBER|Identification code assigned by the manufacturer to a particular hardware model or component.|To identify the exact hardware model for inventory and replacement purposes.|
|MANUFACTURING DATE|Date on which the transceiver was manufactured.|To track the age of the hardware and maintain inventory records.|
|DESCRIPTION|Additional information about the transceiver, including its specifications or details.|To understand additional characteristics of the installed transceiver.|
|VENDOR|Company that supplies or manufactures the transceiver.|To identify the transceiver supplier or manufacturer.|
|EMS/NMS IP|IP address of the Element Management System or Network Management System associated with the device.|To identify the management system from which equipment information is collected.|
|EMS/NMS NAME|Name of the Element Management System or Network Management System.|To identify which management system monitors or manages the network equipment.|

### 2.2.3 UBR Board Report

Vendor / technology: Cambium, Radwin / UBR (unlicensed band radio)

A UBR Board Report contains information about the hardware boards installed inside UBR network equipment.

In simple words, a Board is a physical hardware component installed inside a network device that performs specific functions, such as processing data, managing network traffic and providing connectivity.

This report helps us identify which boards are installed in a UBR device, their physical location, hardware details, software versions and manufacturer information.

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Telecom region or state where the UBR equipment is installed.|To identify the geographical region of the equipment.|
|NODE ID|Unique identification number assigned to the UBR network device.|To uniquely identify and track each UBR node.|
|NODE NAME|Name assigned to the UBR network device.|To easily recognize the network equipment.|
|NODE TYPE|Category or model type of the UBR radio (PTP radio, base station / access point or subscriber unit).|To identify the type of equipment installed.|
|CABINET NAME|Name assigned to the cabinet containing the UBR equipment.|To identify the cabinet where the hardware is installed.|
|CABINET SERIAL NUMBER|Unique serial number assigned to the cabinet.|To identify and track a particular cabinet.|
|CABINET PRODUCT NUMBER|Product identification number assigned to the cabinet model.|To identify the exact cabinet model.|
|CABINET INDEX|Number used to identify a particular cabinet in the equipment setup.|To locate the correct cabinet.|
|SHELF NAME|Name assigned to the shelf inside the cabinet.|To identify the shelf containing the board.|
|SHELF NUMBER|Number assigned to a particular shelf.|To identify the exact shelf location.|
|SHELF PRODUCT NAME|Product or model name of the shelf.|To identify the shelf type and its specifications.|
|SHELF SERIAL NUMBER|Unique serial number assigned to the shelf.|To track and identify the physical shelf.|
|SLOT INDEX|Number used to identify a particular slot inside the shelf.|To locate the exact position where the board is installed.|
|INDEX ON SLOT|Number used to identify a particular position or component within a slot.|To distinguish between multiple components or positions associated with the same slot.|
|BOARD NAME|Name assigned to the installed hardware board.|To identify the board and understand its function.|
|BOARD PRODUCT CODE|Unique product identification code assigned to the board model.|To identify the exact board model for inventory and validation.|
|BOARD SERIAL NUMBER|Unique serial number assigned to an individual board.|To identify and track a particular physical board.|
|MANUFACTURER|Company that manufactured the UBR equipment or board: Cambium or Radwin.|To identify the equipment vendor.|
|HW VERSION|Hardware version or revision of the installed board or equipment.|To identify the hardware revision and maintain hardware inventory details.|
|SW VERSION|Software version running on the UBR equipment or board.|To track the installed software version and verify software details.|
|EMS IP|IP address of the Element Management System associated with the UBR device.|To identify the management system from which equipment information is collected.|
|EMS NAME|Name of the Element Management System managing the UBR device.|To identify which management system monitors the equipment.|
|SITE ID|Unique identification number assigned to the physical telecom site.|To identify the location where the UBR equipment is installed.|
|SUPPORTED TECHNOLOGY|Technology supported by the equipment (UBR).|To identify which network technologies the equipment can support.|
|BOARD DISCOVERY SOURCE|Where the board information came from: the NMS dump, or a static sheet where the NMS does not report the board.|To identify where the board details came from and verify their accuracy.|

### 2.2.4 UBR Transceiver Report

Vendor / technology: Cambium, Radwin / UBR (unlicensed band radio)

A UBR Transceiver Report contains information about the transceiver modules installed in UBR (Unlicensed Band Radio) network equipment.

In simple words, a Transceiver is a hardware component that sends and receives data signals between network devices. It is commonly used for optical fibre or electrical connections.

This report helps us identify which transceivers are installed in UBR equipment, their location, type, manufacturer, serial number and other hardware details.

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Telecom region or state where the UBR equipment is installed.|To identify the geographical region of the equipment.|
|NODE ID|Unique identification number assigned to the UBR network device.|To uniquely identify the device in which the transceiver is installed.|
|NODE NAME|Name assigned to the UBR network device.|To easily recognize the network equipment.|
|SITE ID|Unique identification number assigned to the physical telecom site.|To identify the location where the transceiver is installed.|
|CABINET INDEX|Number used to identify a particular cabinet in the equipment setup.|To locate the cabinet containing the transceiver.|
|SHELF INDEX|Number used to identify a particular shelf inside the cabinet.|To identify the exact shelf where the transceiver is installed.|
|SLOT INDEX|Number used to identify a particular slot inside the shelf.|To locate the slot containing the board or module.|
|INDEX ON SLOT|Number used to identify a particular position or component within a slot.|To distinguish between multiple components or positions associated with the same slot.|
|PORT INDEX|Number used to identify a particular port on the equipment.|To identify the exact port in which the transceiver is installed.|
|TRANSCEIVER TYPE|Type or model of the transceiver module, such as SFP, SFP+ or QSFP.|To identify the type of transceiver and its supported capabilities.|
|TRANSMISSION TYPE|Type of signal transmission supported, such as Optical or Electrical.|To understand how data signals are transmitted through the transceiver.|
|MANUFACTURING|Manufacturing-related information associated with the transceiver.|To maintain manufacturing details of the hardware component.|
|SERIAL NUMBER|Unique identification number assigned to an individual transceiver.|To identify and track a specific transceiver.|
|PART NUMBER|Product identification code assigned by the manufacturer to a particular hardware component.|To identify the exact transceiver model for inventory and replacement.|
|MANUFACTURING DATE|Date on which the transceiver was manufactured.|To track the age of the hardware and maintain inventory records.|
|DESCRIPTION|Additional information about the transceiver, including its specifications or characteristics.|To understand additional details about the installed hardware.|
|VENDOR|Company that manufactures or supplies the transceiver.|To identify the transceiver manufacturer or supplier.|
|EMS/NMS IP|IP address of the Element Management System or Network Management System associated with the UBR device.|To identify the management system from which transceiver information is collected.|
|EMS/NMS NAME|Name of the management system managing the UBR equipment.|To identify which system monitors and manages the device.|

## 2.3 Ports, VLAN and IP reports

### 2.3.1 MW Port Report

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

What the report is: A Port Report contains information about the ports available on network equipment, such as switches, routers, microwave devices and other telecom equipment.

In simple words, a Port is a connection point on a network device through which another device, cable or network connection can be connected.

A Port Report helps us understand which ports are available on a device, what type of ports they are, and how they are being used.

A Port Report helps us identify and validate all connection points available on network equipment, including their port types, MAC addresses, VLAN details and connectivity information.

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|Circle|The telecom circle or geographical area where the equipment is installed.|To identify the region to which the equipment belongs.|
|Node ID|A unique identification number assigned to a network device.|To identify and track a particular device without confusion.|
|Node Name|The name given to a network device.|To easily recognize the device in reports and network systems.|
|Site ID|A unique identification number assigned to the location where the equipment is installed.|To identify the physical site where the device is deployed.|
|Node Type|Defines the category or model type of the network device.|To understand what type of equipment is installed and apply the correct validation logic.|
|Manufacturer|Company that makes the network equipment. Note: in the current port data this column carries NETIQ processing labels (for example "VLAN" or "Rule 9.1 only") instead of the vendor name, and needs correction.|To identify the equipment vendor and apply vendor-specific configurations and logic.|
|Cabinet Index|A number used to identify a particular cabinet in a site.|To identify which cabinet contains the equipment.|
|Shelf Index|A number used to identify a shelf inside a cabinet.|To identify the exact shelf where the equipment is installed.|
|Slot Index|A number that identifies a particular slot in a shelf.|To identify the position where a board is fitted.|
|Index on Slot|Sub-position within a slot, where applicable (0 for all current MW ports).|To distinguish between multiple components associated with the same slot.|
|Port Index|A unique number assigned to a port on a device.|To identify a particular port.|
|Port Name|Name or label of the port, such as ETH1. Empty in the current data.|To recognize which port is being used.|
|Port Type|Type of port: IF (radio interface), ETH, FETH (Fast Ethernet), GETH (Gigabit Ethernet), SFP (optical / electrical module) or STM1.|To understand how the device is connected to another device.|
|VLAN Trunk|VLAN IDs allowed on the port, as a comma-separated list (for example 3333,3357,3358,3359).|To verify whether the port supports communication for multiple network segments.|
|Port Speed|Port data rate in Mbps: 10, 100, 1000, 2500 or 10000.|To check the speed at which data can travel through the port.|
|Port Administrative|Administrative state set in the NMS: Enable or Disable (case varies by source).|To check whether the port is allowed to operate.|
|Port Status|Operational state of the port: Up, Down or Not Present.|To verify whether the port is currently connected and working.|
|Port Level|Classification or level assigned to the port. Empty in the current data.|To identify or categorize ports according to the reporting or network configuration.|
|TX Frequency|Transmit frequency of a radio (IF) port in MHz, for example 14795 to 15327 for 15 GHz or 71250 / 81250 for E-band. Empty for Ethernet and SFP ports.|To identify the frequency used for transmitting data.|
|RX Frequency|Receive frequency of a radio (IF) port in MHz. Empty for Ethernet and SFP ports.|To identify the frequency used for receiving data.|
|Modulation Type|Modulation of a radio (IF) port, from 4 QAM up to 4096 QAM (for example 1024 QAM or 2048 QAM). Empty for Ethernet and SFP ports.|To understand the transmission method and available data capacity.|
|Domain|Identifies the network domain or management group to which the device belongs.|To categorize devices and distinguish between different network domains.|
|NMS IP|The IP address of the Network Management System associated with the device.|To identify the management system used to monitor and manage the device.|
|NMS Name|The name of the Network Management System managing the device.|To identify which management system is responsible for the device.|
|Node MAC Address|The MAC address associated with the network device or its management interface.|To identify the device at the network level.|
|Local Port MAC Address|The MAC address of the local port on the device.|To identify the local connection point used for communication.|
|Port MAC Address|The MAC address assigned to a particular port or network interface.|To identify the specific port interface.|
|Neighbour Port MAC Address|The MAC address of the port on the other device connected to the local port.|To identify the connected port on the other device; NETIQ uses it to confirm which RAN or transmission node is connected to this port.|

### 2.3.2 MW All VLAN Reports

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

What the report is: A VLAN (Virtual Local Area Network) Report contains information about how a physical network is divided into multiple logical networks.

In simple words, VLAN allows a single physical network infrastructure to be divided into separate logical networks so that different services or groups can communicate independently.

For example, one network switch can support multiple VLANs, where each VLAN handles separate network traffic.

Network impact: Missing VLAN on one hop isolates all downstream sites for that traffic.

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Telecom region or state where the equipment is installed.|To identify the geographical region of the network device.|
|NODE ID|Unique identification number assigned to a network device.|To uniquely identify and track each network device.|
|NODE NAME|Name assigned to the network device.|To easily recognize the device in reports and network systems.|
|SITE ID|Unique identification number of the location where the equipment is installed.|To identify the physical site associated with the network device.|
|DESCRIPTION|Additional details or information about the network device or connection.|To understand the purpose or other details of the equipment.|
|DOMAIN|Network domain or group to which the device or connection belongs.|To identify and categorize network connections based on their domain.|
|CABINET|Equipment rack or enclosure that contains network hardware.|To identify where the network equipment is physically placed.|
|SHELF|A section inside the cabinet where network boards are installed.|To identify the specific shelf containing the required equipment.|
|SLOT|A specific position inside a shelf where a board or module is installed.|To locate the exact position of a board within the shelf.|
|INDEX ON SLOT|A number used to identify a particular position or component within a slot.|To distinguish between multiple components or positions associated with the same slot.|
|PORT|A physical or logical connection point used to connect network devices.|To identify the exact connection point used for network communication.|
|MANUFACTURER|Company that manufactures the network equipment, such as Huawei, Ericsson or Nokia.|To identify the equipment vendor and apply the correct vendor-specific logic.|
|NODE TYPE|Category or model type of the network device.|To identify the type of equipment and understand its functionality.|
|VLAN TRUNK|A network connection that carries traffic for multiple VLANs over one link.|To identify connections that support multiple VLANs and verify trunk configuration.|
|NMS IP|IP address of the Network Management System associated with the device.|To identify the management system used to monitor and manage the network device.|
|NMS NAME|Name of the Network Management System associated with the device.|To identify which management system is responsible for the device.|

Note: VLAN Report is not available for UBR.

### 2.3.3 MW IP Report

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|The telecom geographical area where the network device is installed.|To identify the region to which the device belongs.|
|NODE ID|A unique identification number assigned to a network device.|To identify and track a particular device.|
|NODE NAME|The name assigned to the network device.|To easily recognize the device in reports and network systems.|
|SITE ID|A unique identification number assigned to the physical location where the equipment is installed.|To identify the site where the network device is deployed.|
|NODE TYPE|Defines the category or model type of the network device.|To understand what type of equipment is installed.|
|MANUFACTURER|The company that manufactures the network equipment, such as Ericsson, Huawei, Ceragon or Nokia.|To identify the equipment vendor and apply vendor-specific validation logic.|
|IP ADDRESS|The IP address assigned to the network device or its interface.|To identify the device on the network and enable communication with it.|
|VLAN ID|A unique number assigned to a Virtual Local Area Network (VLAN).|To identify which logical network the device or interface belongs to.|
|PLANE TYPE|Network plane the IP address is used for. For MW nodes this is mainly the management (DCN / OAM) plane.|To understand what type of network communication the IP address is used for.|
|IP TYPE|Defines the type or version of the IP address, such as IPv4 or IPv6.|To identify the addressing format used by the device.|
|GATEWAY IP|The IP address of the gateway through which the device communicates with other networks.|To identify the route used to reach devices outside its local network.|
|SUBNET MASK|Defines which part of an IP address represents the network and which part represents the device.|To identify the network range and determine which devices belong to the same network.|
|SUPPORTED TECHNOLOGY|Specifies the network technology supported by the device, such as Ethernet, IP, MPLS or other supported technologies.|To understand which technologies the equipment can work with.|
|EMS/NMS IP|The IP address of the Element Management System or Network Management System associated with the device.|To identify the management system used to monitor and manage the equipment.|
|EMS/NMS NAME|The name of the management system managing the network device.|To identify which management platform is responsible for the device.|

### 2.3.4 UBR Port Report

Vendor / technology: Cambium, Radwin / UBR (unlicensed band radio)

The UBR Port Report provides details about the ports available on UBR network equipment. It shows port information such as port name, type, speed, status, VLAN configuration, frequency details, and MAC addresses.

This report helps us understand how ports are configured and connected to other network devices.

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|Circle|Telecom circle or region where the network equipment is installed.|To identify the geographical region of the equipment.|
|Node ID|Unique identification number assigned to the network node.|To identify a particular node without confusion.|
|Node Name|Name assigned to the network node.|To easily recognize the equipment.|
|Site ID|Unique identification of the location where the node is installed.|To identify the physical site of the equipment.|
|Node Type|Category or type of network equipment.|To understand what kind of equipment is being used.|
|Manufacturer|Company that manufactured the UBR equipment: Cambium or Radwin. Empty in the current port data.|To identify the equipment vendor.|
|Cabinet Index|Number or identifier of the cabinet containing the equipment.|To identify which cabinet holds the equipment.|
|Shelf Index|Number or identifier of the shelf inside the cabinet.|To identify the shelf where the equipment is installed.|
|Slot Index|Number of the slot inside the shelf.|To identify the slot where the board is installed.|
|Index on Slot|Position or sequence number of the component within a slot.|To identify the exact component position.|
|Port Index|Unique number or sequence assigned to a port.|To identify a particular port on the equipment.|
|Port Name|Name assigned to the port.|To recognize the port easily.|
|Port Type|Type of port: IF (radio interface) or eth (Ethernet).|To understand what kind of connection the port supports.|
|VLAN Trunk|VLAN ID carried on the port, for example 3232 or 3355.|To verify VLAN trunk configuration.|
|Port Speed|Port data rate as reported, for example "1000 Mb/s" or "100 Mbps".|To check the speed supported by the port.|
|Port Administrative|Administrative state of the port. Empty for UBR ports in the current data.|To check whether the port is allowed to operate.|
|Port Status|Operational state of the port: Up, Down, Connected or Not Connected (Radwin).|To check whether the port is working or not.|
|Port Level|Classification or level assigned to the port. Empty in the current data.|To identify the port's category or position in the network structure.|
|TX Frequency|Transmit frequency of the port. Empty for UBR ports; the radio frequency is in the UBR Link Report.|To verify the transmission frequency.|
|RX Frequency|Receive frequency of the port. Empty for UBR ports; the radio frequency is in the UBR Link Report.|To verify the receiving frequency.|
|Modulation Type|Modulation of the port. Empty for UBR ports; the radio modulation is in the UBR Link Report.|To understand the transmission method and capacity.|
|Domain|Network domain or grouping to which the equipment belongs.|To identify the network segment or domain associated with the port.|
|NMS IP|IP address of the Network Management System connected to or managing the equipment.|To identify the management system using its IP address.|
|NMS Name|Name of the Network Management System.|To recognize which management system manages the equipment.|
|Node MAC Address|Unique hardware address of the network node.|To identify the network device at the hardware level.|
|Local Port MAC Address|MAC address assigned to the local port of the equipment.|To identify the local end of a network connection.|
|Port MAC Address|MAC address associated with the port.|To identify the port at the hardware level.|
|Neighbour Port MAC Address|MAC address of the port connected to the local port on the other device.|To identify the connected port on the other device; NETIQ uses it to confirm which RAN or transmission node is connected to this port.|

### 2.3.5 UBR IP Report

Vendor / technology: Cambium, Radwin / UBR (unlicensed band radio)

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Name of the telecom circle or region where the network equipment is located.|To identify the geographical region.|
|NODE ID|A unique identification number assigned to a network device.|To identify and track each device uniquely.|
|NODE NAME|The name given to the network device.|To easily recognize the device.|
|IP ADDRESS|The IP address assigned to the device or its network interface.|To communicate with and identify the device over the network.|
|VLAN ID|A unique number used to separate network traffic into different virtual networks.|To keep different types of network traffic separate.|
|PLANE TYPE|Network plane the IP address is used for. For UBR radios this is mainly the management plane.|To understand the purpose of the IP address in the network.|
|IP TYPE|IP address version: IPv4 or IPv6.|To identify the addressing format used by the device.|
|GATEWAY IP|The IP address of the gateway through which network traffic reaches other networks.|To allow communication outside the local network.|
|SUBNET MASK|Defines which part of an IP address belongs to the network and which part belongs to a device.|To identify devices within the same network.|
|SITE ID|A unique identification number assigned to a physical telecom site.|To identify the location where the equipment is installed.|
|SUPPORTED TECHNOLOGY|Specifies the network technology supported by the equipment|To understand which network technologies the equipment supports.|
|NODE TYPE|Specifies the category of network equipment|To identify the type and role of the equipment.|
|MANUFACTURER|Company that manufactured the UBR equipment: Cambium or Radwin.|To identify the equipment vendor.|
|EMS/NMS IP|The IP address of the system used to monitor and manage the network equipment.|To identify the management system connected to the device.|
|EMS/NMS NAME|The name of the EMS/NMS system that manages the network equipment.|To identify which management system controls the device.|
|CREATED DATE|The date when the record was first added to the system.|To know when the information was initially created.|
|LAST UPDATED|The date when the record was most recently modified or refreshed.|To check whether the information is up to date.|
|LATITUDE|The geographical coordinate that identifies the north-south position of the site.|To locate the site on a map.|
|LONGITUDE|The geographical coordinate that identifies the east-west position of the site.|To locate the exact site on a map.|

## 2.4 Link reports

### 2.4.1 MW Link Inventory Report

Vendor / technology: Ceragon, Huawei, Aviat, Ericsson, Nokia / MW (licensed microwave)

What the report is: A Transmission Link Report is a report that contains information about connections between two network devices or sites. It helps identify how data travels from one network location to another through transmission equipment.

In simple words, it tells us which two network devices are connected, how they are connected, and which ports or links are used for communication.

Usage: Backhaul capacity planning, link health, frequency plan, plan-vs-actual.

Network impact: A low received signal level (RSL), frequent drops to a low ACM level or capacity below demand cause congestion or outages for all sites behind the hop.

A Transmission Link Report helps us understand and validate the connectivity between two network devices or sites and ensures that the network connections are correctly mapped in NETIQ.

Parameter details

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|The telecom geographical area where the link is installed.|To identify the region to which the link belongs.|
|LINK ID|NETIQ ID of the radio link, built from the two node IDs and their port positions, for example 10.204.200.75_BR-1-1-0-0-1_10.204.200.73_BR-1-1-0-0-1 (cabinet-shelf-slot-index-port at each end).|To identify and track a particular link.|
|LINK NAME|Name of the link as <Site 1>-<Site 2>, for example BHDPA-01_BR-BHSVG-01_BR.|To easily recognize the link in reports.|
|EQUIPMENT 1 MODEL|Equipment model at the first end, for example Ceragon IP-20C or IP-50CX.|To identify the equipment used at Site 1.|
|EQUIPMENT 2 MODEL|Equipment model at the second end, for example Ceragon IP-20C or IP-50CX.|To identify the equipment used at Site 2.|
|VENDOR|Company that manufactured the microwave equipment: Ceragon, Huawei, Aviat, Ericsson or Nokia.|To identify the equipment manufacturer.|
|SITE 1|The name or identification of the first site connected through the link.|To identify the starting location of the connection.|
|SITE 2|The name or identification of the second site connected through the link.|To identify the other end of the connection.|
|NE ID 1|The unique identification number of the network element at Site 1.|To identify the first network device.|
|NODE NAME 1|The name of the network device at Site 1.|To recognize the first device.|
|NE ID 2|The unique identification number of the network element at Site 2.|To identify the second network device.|
|NODE NAME 2|The name of the network device at Site 2.|To recognize the second device.|
|VLAN|VLAN IDs configured at the two ends, as <VLANs at Node 1>-<VLANs at Node 2>; "-" when not available.|To identify the network segment or VLAN configuration used for communication.|
|IF BOARD 1|Radio slot or modem card that carries the link at the first end, for example slot_radio_1, slot_radio_2 or RMC-B (radio modem card).|To identify the board responsible for handling signals and communication at Site 1.|
|IF BOARD 2|Radio slot or modem card that carries the link at the second end, for example slot_radio_1, slot_radio_2 or RMC-B.|To identify the board responsible for handling signals and communication at Site 2.|
|ODU1|Outdoor radio unit at the first end, for example Ceragon RFU-20C, RFU-50CX or RFU-20S.|To identify the outdoor radio equipment transmitting or receiving signals at Site 1.|
|ODU2|Outdoor radio unit at the second end, for example Ceragon RFU-20C, RFU-50CX or RFU-20S.|To identify the outdoor radio equipment transmitting or receiving signals at Site 2.|
|LINK CONFIGURATION|Protection and capacity configuration of the link: 1+0, 1+0(EBAND), 2+0 XPIC, 4+0 XPIC or MIMO.|To understand how the connection is designed and configured.|
|ETHERNET CAPACITY|Ethernet throughput the link can carry, in Mbps (for example 261, 522 or 1146).|To check how much data the connection can carry.|
|SITE1 MAX E1 CAPACITY|Capacity at Site 1 expressed as the number of E1 (2 Mbit/s) equivalents.|To understand the E1 capacity supported at the first site.|
|FREQ CHANNEL TX|Transmit frequency of the link in MHz, for example 14795 to 15327 for 15 GHz or 71250 / 81250 for E-band.|To identify the frequency used for sending signals.|
|MODULATION|Current modulation of the link, for example 512 QAM, 2048 QAM or 4096 QAM; "SFEC / WFEC" and "Strong / Light EFC" show the error-correction strength used with 1024 QAM.|To understand the method used to transmit data and its capacity.|
|FREQ CHANNEL RX|Receive frequency of the link in MHz (the paired channel of the TX frequency).|To identify the frequency used for receiving signals.|
|TOTAL LINK CAPACITY|Total radio capacity of the link in Mbps, all carriers together.|To understand the overall capacity available on the link.|
|CHANNEL SPACING|Channel bandwidth in MHz: 28 or 56 for 15 GHz links and 250 for E-band links (some values carry a leading zero, such as 028).|To identify the frequency separation and verify radio channel configuration.|
|FREQ BAND|Licensed band of the link in GHz, for example 15 or 80 (E-band); other circles also use 7, 13, 18 and 23 GHz.|To identify the frequency band used by the link.|
|HIGHEST MODULATION NODE 1|Highest modulation (ACM profile) at Node 1. In the current data this column holds the same values as Node1 Max ACM.|To identify the maximum modulation capability of the first device.|
|HIGHEST MODULATION NODE 2|Highest modulation (ACM profile) at Node 2. In the current data this column holds the same values as Node2 Max ACM.|To identify the maximum modulation capability of the second device.|
|Node1 Max ACM|Highest Adaptive Coding and Modulation (ACM) profile configured at Node 1. ACM lowers modulation automatically in bad weather to keep the link up, and raises it again in clear weather.|To know the maximum capacity the link can reach at the first end; if the link never reaches it, check the path for fading or alignment.|
|Node2 Max ACM|The maximum Adaptive Coding and Modulation level configured at Node 2.|To identify the highest adaptive transmission level available at the second end.|
|Node1 Min ACM|The minimum Adaptive Coding and Modulation level configured at Node 1.|To know the most robust level the link falls back to; the capacity at this level is what survives a fade.|
|Node2 Min ACM|The minimum Adaptive Coding and Modulation level configured at Node 2.|To identify the lowest adaptive transmission level allowed at the second end.|
|NE1 CABINET INDEX|Identifies the cabinet containing the first network device.|To locate the equipment at Site 1.|
|NE1 SHELF INDEX|Identifies the shelf inside the first device's cabinet.|To identify the shelf where the equipment is installed.|
|NE1 SLOT|Identifies the slot where the required board is installed at Node 1.|To locate the board inside the equipment.|
|NE1 PORT|Identifies the port used for the link at Node 1.|To identify the connection point at the first end.|
|NE2 CABINET INDEX|Identifies the cabinet containing the second network device.|To locate the equipment at Site 2.|
|NE2 SHELF INDEX|Identifies the shelf inside the second device's cabinet.|To identify the shelf where the equipment is installed.|
|NE2 SLOT|Identifies the slot where the required board is installed at Node 2.|To locate the board inside the equipment.|
|NE2 PORT|Identifies the port used for the link at Node 2.|To identify the connection point at the second end.|
|NE1 INDEX ON SLOT|Identifies a specific position or sub-index within a slot at Node 1, where applicable.|To distinguish between multiple components or interfaces associated with the same slot.|
|NE2 INDEX ON SLOT|Identifies a specific position or sub-index within a slot at Node 2, where applicable.|To distinguish between multiple components or interfaces associated with the same slot.|
|LOWEST ORDER AM NODE 1|Lowest modulation (ACM profile) at Node 1, for example 4 QAM or BPSK. In the current data this column holds the same values as Node1 Min ACM.|To understand the lowest modulation level associated with the first device.|
|LOWEST ORDER AM NODE 2|Lowest modulation (ACM profile) at Node 2. In the current data this column holds the same values as Node2 Min ACM.|To understand the lowest modulation level associated with the second device.|
|NODE1 MAX TX POWER (24-HOUR)|Highest transmit power at Node 1 in the last 24 hours, in dBm (typically 14 to 19 dBm).|To monitor the maximum signal transmission power at the first end.|
|NODE2 MAX TX POWER (24-HOUR)|Highest transmit power at Node 2 in the last 24 hours, in dBm (typically 14 to 19 dBm).|To monitor the maximum signal transmission power at the second end.|
|NODE1 MIN TX POWER (24-HOUR)|Lowest transmit power at Node 1 in the last 24 hours, in dBm.|To monitor the minimum signal transmission power at the first end.|
|NODE2 MIN TX POWER (24-HOUR)|Lowest transmit power at Node 2 in the last 24 hours, in dBm.|To monitor the minimum signal transmission power at the second end.|
|NODE1 MAX RX LEVEL (24-HOUR)|Highest received signal level at Node 1 in the last 24 hours, in dBm (typically -30 to -35 dBm).|To monitor the strongest received signal at the first end.|
|NODE2 MAX RX LEVEL (24-HOUR)|Highest received signal level at Node 2 in the last 24 hours, in dBm (typically -30 to -35 dBm).|To monitor the strongest received signal at the second end.|
|NODE1 MIN RX LEVEL (24-HOUR)|Lowest received signal level at Node 1 in the last 24 hours, in dBm.|To monitor the weakest received signal at the first end; a level close to the receiver threshold means low fade margin (rain fade, antenna misalignment or obstruction).|
|NODE2 MIN RX LEVEL (24-HOUR)|Lowest received signal level at Node 2 in the last 24 hours, in dBm.|To monitor the weakest received signal at the second end; a level close to the receiver threshold means low fade margin (rain fade, antenna misalignment or obstruction).|
|NODE1 ATPC STATUS|Automatic Transmit Power Control at Node 1: Enable or Disable. "Mismatch! Enable ::: Disable" means the two ends of the link are set differently.|To check whether transmission power is automatically adjusted at the first end.|
|NODE2 ATPC STATUS|Automatic Transmit Power Control at Node 2: Enable or Disable. "Mismatch! Enable ::: Disable" means the two ends of the link are set differently.|To check whether transmission power is automatically adjusted at the second end.|
|D-XPIC TX FREQUENCY|Transmit frequency (MHz) of the second XPIC pair in a 4+0 XPIC (double XPIC) link. Empty for other configurations.|To verify the frequency plan of the second polarisation.|
|D-XPIC RX FREQUENCY|Receive frequency (MHz) of the second XPIC pair in a 4+0 XPIC link. Empty for other configurations.|To verify the frequency plan of the second polarisation.|
|AGGREGATE NODE 1 (SITE A)|Node ID of the other radio node at Site A that carries part of the same aggregated link (4+0 XPIC, MIMO or multi-radio links). Empty for a single-radio link.|To identify the aggregation relationship of the first node.|
|AGGREGATE NODE 2 (SITE B)|Node ID of the other radio node at Site B that carries part of the same aggregated link. Empty for a single-radio link.|To identify the aggregation relationship of the second node.|
|AGG LINK ID|ID that groups all radio links between the same two sites in the same band, as <Site 1>-<Site 2>_<Vendor>_<Band>, for example BHDPA-01_BR-BHSVG-01_BR_Ceragon_15.|To identify the parent or associated aggregated connection.|
|AGG LINK DETAILS|List of the member Link IDs that make up the aggregated link.|To understand how the microwave link is associated with other links or network connections.|
|EMS1/NMS IP1|IP address of the NMS that manages the first network element.|To identify the system managing the first device.|
|ENM1/NMS1 NAME|Name of the NMS that manages the first network element, for example Ceragon_Netmaster_BH5.|To identify which management platform manages the first device.|
|EMS2/NMS IP2|The IP address of the management system associated with the second network element.|To identify the system managing the second device.|
|ENM2/NMS2 NAME|Name of the NMS that manages the second network element, for example Ceragon_Netmaster_BH5.|To identify which management platform manages the second device.|
|LINK TYPE|Link type as <Vendor>_Link or <Vendor>_Eband_Link, for example Ceragon_Link or Ceragon_Eband_Link.|To classify the link according to its configuration or purpose.|
|SITE2 MAX E1 CAPACITY|Capacity at Site 2 expressed as the number of E1 (2 Mbit/s) equivalents.|To understand the E1 capacity supported at the second site.|

### 2.4.2 UBR Link Inventory Report

Vendor / technology: Cambium, Radwin / UBR (unlicensed band radio)

UBR (Unlicensed Band Radio) Link Report is a telecom network report that provides information about wireless transmission links connecting two network devices or telecom sites through licence-exempt (5 GHz) radio.

In simple words, a UBR Link Report tells us which two network devices are connected, how they are connected, what equipment is used, and how much data the connection can carry.

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Name of the telecom circle or region where the transmission link is installed.|To identify the geographical region.|
|TRANSMISSION LINK ID|NETIQ ID of the UBR link, built from the two node IDs and their port positions.|To identify and track each link uniquely.|
|LINK NAME|Name of the link as <Site 1>-<Site 2>, for example BHARR-49-BSARR-80.|To easily recognize the link.|
|NODE 1 ID|Unique identification number of the first network device connected to the link.|To identify the first device.|
|NODE 1 NAME|Name of the first network device.|To recognize the device.|
|SITE 1|Site ID or location identifier of the first device.|To identify where the first device is installed.|
|NODE 1 TYPE|Radio model at the first end, for example Cambium ePMP Force 400C, ePMP Force 300-25, PTP 550E or Radwin RW2000-Alpha INT.|To understand the type of device.|
|NODE 1 DEVICE MODE|Mode of the first radio: SM (Cambium subscriber module) or PTP SU (Radwin subscriber unit). Node 1 is the remote / subscriber end.|To identify the equipment model or operating configuration.|
|NODE 1 CABINET INDEX|Cabinet number or position where the equipment is installed.|To identify the cabinet containing the device.|
|NODE 1 SHELF INDEX|Shelf number or position inside the cabinet.|To identify the shelf where the equipment is placed.|
|NODE 1 SLOT INDEX|Slot number where the board is installed inside the shelf.|To locate the board.|
|NODE 1 INDEX ON SLOT|Identifies the position or index of the component within a slot.|To identify the exact component position.|
|NODE 1 PORT INDEX|Port number through which the first device is connected to the link.|To identify the connection point.|
|NODE 1 BOARD|Board of the first radio; for all-outdoor UBR radios this is the radio model itself.|To identify which hardware board provides the connection.|
|NODE 2 ID|Unique identification number of the second network device.|To identify the second device.|
|NODE 2 DEVICE MODE|Mode of the second radio: AP (Cambium access point) or PTP HBS (Radwin hub base station). Node 2 is the access point / base end.|To identify the equipment model or operating configuration.|
|NODE 2 NAME|Name of the second network device.|To recognize the second device.|
|SITE 2|Site ID or location identifier of the second device.|To identify where the second device is installed.|
|NODE 2 TYPE|Radio model at the second end.|To understand the type of device.|
|NODE 2 CABINET INDEX|Cabinet number or position where the second device is installed.|To identify the cabinet.|
|NODE 2 SHELF INDEX|Shelf number or position inside the cabinet.|To identify the shelf.|
|NODE 2 SLOT INDEX|Slot number where the board is installed.|To locate the board.|
|NODE 2 INDEX ON SLOT|Identifies the position or index of the component within the slot.|To identify the exact component position.|
|NODE 2 PORT INDEX|Port number through which the second device is connected to the link.|To identify the connection point.|
|NODE 2 BOARD|Board of the second radio; for all-outdoor UBR radios this is the radio model itself.|To identify the hardware board used for the connection.|
|NODE CATEGORY|Transmission domain of the link: UBR.|To understand how the node is categorized in the network.|
|FREQUENCY TX (MHZ)|Centre frequency of the radio channel, for example "5830 MHz" (values between 4930 and 5830 MHz in the current data).|To identify the frequency used for signal transmission.|
|FREQUENCY TX 2 (MHZ)|Frequency of a second radio on the same link, if any. Empty in the current data.|To identify an additional transmission frequency.|
|FREQ BAND|Frequency band of the link, shown as "5G" meaning the 5 GHz band (not 5G NR).|To identify the radio frequency band.|
|CHANNEL SPACING (MHZ)|Channel width in MHz: 20, 40 or 80.|To check the channel width, which together with modulation decides the link capacity.|
|CHANNEL SPACING 2 (MHZ)|Channel width of a second radio on the same link, if any. Empty in the current data.|To capture additional channel spacing configuration.|
|UL MODULATION (MHZ)|Uplink modulation and coding rate, for example "256-QAM 5/6" or "64-QAM 3/4"; "2x" means two MIMO streams. The column label shows MHz, but the value is a modulation.|To understand how uplink data is transmitted.|
|UL MODULATION 2 (MHZ)|Uplink modulation of a second radio or stream, where reported.|To capture a second uplink configuration.|
|DL MODULATION (MHZ)|Downlink modulation and coding rate, for example "256-QAM 5/6"; "2x" means two MIMO streams. The column label shows MHz, but the value is a modulation.|To understand how downlink data is transmitted.|
|DL MODULATION 2 (MHZ)|Downlink modulation of a second radio or stream, where reported.|To capture a second downlink configuration.|
|AGGREGATION LINK ID|Group ID of the link as <Link name>_<Vendor>_5G_<configuration>, for example BHARR-49-BSARR-80_Cambium_5G_1+0.|To identify links working together to provide higher capacity.|
|ODU 1|Radio unit at the first end; UBR radios are all-outdoor, so this is the radio model.|To identify the outdoor radio equipment at the first end.|
|ODU 2|Radio unit at the second end; UBR radios are all-outdoor, so this is the radio model.|To identify the outdoor radio equipment at the second end.|
|LINK TYPE|Link type as <Vendor>_UBR_Link: Cambium_UBR_Link or Radwin_UBR_Link.|To identify the technology or type of link.|
|LINK CONFIGURATION|Configuration of the link, normally 1+0.|To understand the link setup and protection arrangement.|
|ETHERNET CAPACITY|Ethernet capacity of the link, for example 100, 200 or 400 Mbps; in the current data it follows the channel width (20, 40 or 80 MHz).|To understand how much data the Ethernet connection can carry.|
|TOTAL LINK CAPACITY|Total capacity of the link, for example 100, 200 or 400 Mbps.|To understand the overall capacity of the link.|
|ANTENNA GAIN (DBI)|Gain of the antenna in dBi, for example 25, 29, 32 or 34.|To understand antenna signal strength and performance.|
|TX POWER (DBM)|Transmit power of the radio in dBm (typically 15 to 23 dBm); in the 5 GHz band the allowed power is capped by regulation.|To check the transmission power.|
|TX POWER 2 (DBM)|Transmit power of a second radio, where reported.|To capture the second transmitter's power level.|
|CAPACITY LICENSE|Licensed capacity limit of the radio. Empty in the current data.|To check the capacity allowed by the equipment license.|
|UL RSS (DBM)|Received signal strength in the uplink direction, in dBm (typically -44 to -51 dBm). Values closer to 0 are stronger.|To check the signal strength received for uplink communication.|
|UL RSS 2 (DBM)|Uplink received signal strength of a second radio, where reported. Empty in the current data.|To capture the second uplink signal measurement.|
|DL RSS (DBM)|Received signal strength in the downlink direction, in dBm (typically -44 to -51 dBm). Values closer to 0 are stronger.|To check the signal strength received for downlink communication.|
|VLAN 1|VLAN ID configured at the first end, for example 3232 or 3355.|To identify the virtual network assigned to the first end.|
|VLAN 2|VLAN ID configured at the second end.|To identify the virtual network assigned to the second end.|
|NMS IP 1|IP address of the network management system managing the first device.|To identify the management system of Node 1.|
|NMS IP 2|IP address of the network management system managing the second device.|To identify the management system of Node 2.|
|NMS NAME 1|Name of the NMS that manages the first radio, for example Cambium-BH or Radwin-Manesar.|To identify the management platform of Node 1.|
|NMS NAME 2|Name of the NMS that manages the second radio.|To identify the management platform of Node 2.|
|LINK NMS IP|IP address of the management system associated with the transmission link.|To identify the system managing the link.|
|LINK NMS NAME|Name of the NMS that holds the link, for example Cambium-BH or Radwin-Manesar.|To identify which management system manages the link.|

## 2.5 Planned vs Configured Link Report (MW Deployed HOP Report)

The MW Deployed HOP Report helps compare microwave links recorded in the deployed network with the HOPs and their configurations available in the active NMS, so that missing links, incorrect mappings and configuration differences can be identified. Each deployed (planned) HOP is matched to an active NMS HOP using its Site A / Site B pair; the deployed and active values for node model, HOP type, TX / RX frequency, channel spacing and modulation are then compared. A HOP with no active match is reported through its NMS status.

|**Attribute**|**Description (What is it?)**|**Why it is used**|
|---|---|---|
|CIRCLE|Name of the telecom circle or region where the HOP is deployed.|To identify the geographical region.|
|Deployed Link Plan Id|Unique identification number of the planned transmission link.|To identify the link plan associated with the deployed connection.|
|Deployed HOP ID|Unique identification number assigned to the deployed microwave connection.|To identify and track each HOP.|
|Deployed HOP Site A|Name or ID of the first telecom site connected through the HOP.|To identify the starting site of the connection.|
|Deployed HOP Site B|Name or ID of the second telecom site connected through the HOP.|To identify the other end of the connection.|
|Deployed HOP Manufacturer|Company that manufactured the microwave equipment, such as Ericsson, Huawei or Nokia.|To identify the equipment vendor.|
|Deployed HOP Type|Type or category of the deployed microwave connection or equipment.|To understand what type of HOP is deployed.|
|Deployed HOP MW Chasis Site A|Microwave chassis (the physical equipment frame that holds the boards) recorded for Site A in the deployment data.|To identify the microwave equipment installed at the first site.|
|Deployed HOP MW Chasis Site B|Microwave chassis recorded for Site B in the deployment data.|To identify the microwave equipment installed at the second site.|
|Deployed HOP TX Frequency|Frequency used by the deployed equipment to transmit radio signals.|To verify the transmission frequency.|
|Deployed HOP RX Frequency|Frequency used by the deployed equipment to receive radio signals.|To verify the receiving frequency.|
|Deployed HOP NMS STATUS|Whether the deployed HOP was found in the active NMS data (for example found / not found).|To find planned links that are missing from the NMS or wrongly mapped.|
|Deployed HOP Site A Latitude|North-south geographical coordinate of Site A.|To locate Site A on a map.|
|Deployed HOP Site A Longitude|East-west geographical coordinate of Site A.|To identify the exact geographical location of Site A.|
|Deployed HOP Site B Latitude|North-south geographical coordinate of Site B.|To locate Site B on a map.|
|Deployed HOP Site B Longitude|East-west geographical coordinate of Site B.|To identify the exact geographical location of Site B.|
|Active NMS HOP ID|Unique identification number of the HOP available in the active NMS data.|To identify the currently active HOP in the management system.|
|Active NMS HOP Name|Name assigned to the HOP in the active NMS system.|To recognize the HOP in the management system.|
|Deployed HOP Site A Node Model|Model name of the microwave device installed at Site A.|To identify the equipment model at the first site.|
|Deployed HOP Site B Node Model|Model name of the microwave device installed at Site B.|To identify the equipment model at the second site.|
|Deployed Channel Spacing|Frequency gap between adjacent radio channels configured for the deployed HOP.|To verify the channel configuration.|
|Deployed Modulation|Modulation scheme used by the deployed HOP to transmit data, such as QPSK or 16QAM.|To understand the radio transmission configuration.|
|Active HOP Site A Node Model|Model name of the active microwave device at Site A.|To identify the currently active equipment model at the first site.|
|Active HOP Site B Node Model|Model name of the active microwave device at Site B.|To identify the currently active equipment model at the second site.|
|Active HOP TX Frequency|Current transmission frequency configured in the active NMS.|To check the active transmission frequency.|
|Active HOP RX Frequency|Current receiving frequency configured in the active NMS.|To check the active receiving frequency.|
|Active HOP Channel Spacing|Channel spacing configured for the active HOP.|To verify the current channel spacing.|
|Active HOP Type|Type or category of the HOP available in the active NMS.|To identify the active HOP configuration.|
|Active HOP Modulation|Modulation scheme currently configured in the active NMS.|To verify the active radio configuration.|
