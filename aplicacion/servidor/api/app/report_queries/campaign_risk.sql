-- Single definition shared by final_report.py and the generated Grafana panel.
-- Lifetime, individual recipients, one result per campaign. Never average scores.
SELECT organization_id, campaign_id,
  CASE WHEN SUM(sent_users)>0
    AND SUM(open_users)<=SUM(sent_users)
    AND SUM(click_users)<=SUM(sent_users)
  THEN LEAST(100,ROUND(
    SUM(open_users)::numeric/SUM(sent_users)*25
    + SUM(click_users)::numeric/SUM(sent_users)*55
    + CASE MAX(difficulty) WHEN 'alta' THEN 5 WHEN 'media' THEN 10 ELSE 15 END,
    0))::integer END AS hooklight_risk_score
FROM human_risk_score
GROUP BY organization_id,campaign_id
