-- The only Oracle login the SQL Agent should use. Run as a DBA in SQL*Plus, never as the app.
-- It owns nothing and can only read, so no question, model output or app bug can delete, truncate or drop anything.
-- It asks once for the schema that owns the NETIQ tables (put the same name in ORACLE_SCHEMA in .env) and for the new
-- login's password, which is not shown. VERIFY OFF: SQL*Plus would otherwise print each line with the password in it.
SET VERIFY OFF
ACCEPT netiq_owner CHAR PROMPT 'Schema that owns the NETIQ tables: '
ACCEPT password CHAR PROMPT 'Password for netiq_ai_ro: ' HIDE
CREATE USER netiq_ai_ro IDENTIFIED BY "&password";
UNDEFINE password
GRANT CREATE SESSION TO netiq_ai_ro;

-- One line per table in configs/sql_allowlist.yaml. SELECT only: never a role, never ANY privileges.
GRANT SELECT ON &netiq_owner..AI_CELL_RU_MAPPING_OUTPUT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..AI_DAILY_NETWORK_CHANGE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..AI_MW_FREQUENCY_DEVIATION TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..AI_MW_LINK_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..AI_RAN_DISMANTLED_HARDWARE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..AI_RAN_DUPLICATE_RECORD TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..AI_RAN_GPS_IMPUTATION_OUTPUT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..AI_RAN_UPGRADE_AUDIT_OUTPUT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..BOARD_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..BOARD_MW_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CABINET_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CELL4G_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CELL5G_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CELLS_2G TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CELL_AUDIT_BASELINE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CIRCLE_DATA_VERSION TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CIRCLE_MAP TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..CORE_IP_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..ETHERNET_PORT_MW_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..FREQUENCY_TABLE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..FTTH_HARDWARE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..FTTH_LINK TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..FTTH_NODE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..FTTH_PORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..HOP_CAPACITY_CONFIG TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..INVENTORY_METRICS TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..IP_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..IP_MW_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..MIDS_SITES TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..MIDS_TRLINK TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..MISSING_PARAMETER_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..MW_HARDWARE_VALIDATION TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..MW_NODE_DUPLICATE_SUMMARY TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..MW_TRANSCEIVER_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..NODE_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..NODE_MW_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..PORT_MW_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..SITE_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..SITE_PREDICTION_RESULTS TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..SITE_REPORT_MW_VIEW TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..SITE_VIEW TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..STITCHING_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..STITCHING_LINEAR_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..TR_LINK_MW_DATA TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_CELL4G_COMPLETE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_CELL5G_COMPLETE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_LINK_CONFIG_COMBINED TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_MW_NODE_AUDIT_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_MW_TR_LINK_AUDIT_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_MW_TR_LINK_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_NEW_CELL_2G TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_PLAN_VS_CONFIG_TRLINK TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_RAN_CHANGE_DETAILS TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_UBR_TR_LINK_AUDIT_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..VW_UBR_TR_LINK_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..V_CELL_INFERENCE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..V_NODE_INFERENCE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..V_STITCHING_REPORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..WIRELINE_BOARD TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..WIRELINE_LINK TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..WIRELINE_LOGICAL_INTERFACE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..WIRELINE_NODE TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..WIRELINE_PORT TO netiq_ai_ro;
GRANT SELECT ON &netiq_owner..WIRELINE_VLANIP TO netiq_ai_ro;
