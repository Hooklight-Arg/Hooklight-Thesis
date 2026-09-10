const fs = require("fs");
const path = require("path");

const [sourceDir, outputDir, postgresId, googleSheetsId, mailgunId] = process.argv.slice(2);

if (![sourceDir, outputDir, postgresId, googleSheetsId, mailgunId].every(Boolean)) {
  throw new Error("Usage: node prepare_production_workflows.js SOURCE OUTPUT POSTGRES_ID SHEETS_ID MAILGUN_ID");
}

const postgresCredential = { id: postgresId, name: "PostgreSQL Hooklight App Production" };
const sheetsCredential = { id: googleSheetsId, name: "Google Sheets Production" };
const mailgunCredential = { id: mailgunId, name: "Mailgun Production" };

const workflow1 = read("Workflow 1 - Campaign Sending - Corrected.json");
const sourceSheetNode = workflow1.nodes.find((node) => node.type === "n8n-nodes-base.googleSheets");
const sourceDocumentId = sourceSheetNode?.parameters?.documentId;
const sourceSheetName = sourceSheetNode?.parameters?.sheetName;

if (!sourceDocumentId || JSON.stringify(sourceDocumentId).includes("REPLACE")) {
  throw new Error("Workflow 1 does not contain a usable Google Sheet configuration");
}

const workflows = [
  ["Workflow 2 - Email Open Tracking - Corrected.json", "6pdYRBMUzVTeGPBu"],
  ["Workflow 3 - Click Event Tracking - Corrected.json", "LDa6WdINuQpjaGIj"],
  ["Workflow 4 - Hooklight IA Draft Generation - Persistent.json", "9QfF8Ac3uHb0Vt7Z"],
  ["Workflow 5 - Hooklight IA Approved Sending TEMPLATE.json", "oVTr5sqBA6ESr5IJ"],
];

fs.mkdirSync(outputDir, { recursive: true });

for (const [fileName, id] of workflows) {
  const workflow = read(fileName);
  workflow.id = id;
  workflow.active = false;

  for (const node of workflow.nodes) {
    if (node.type === "n8n-nodes-base.postgres") {
      node.credentials = { postgres: postgresCredential };
    }
    if (node.type === "n8n-nodes-base.googleSheets") {
      node.credentials = { googleSheetsOAuth2Api: sheetsCredential };
      node.parameters.documentId = sourceDocumentId;
      node.parameters.sheetName = sourceSheetName;
    }
    if (node.type === "n8n-nodes-base.mailgun") {
      node.credentials = { mailgunApi: mailgunCredential };
    }
  }

  fs.writeFileSync(path.join(outputDir, `${id}.json`), JSON.stringify(workflow));
}

console.log(`prepared_workflows=${workflows.length}`);

function read(fileName) {
  return JSON.parse(fs.readFileSync(path.join(sourceDir, fileName), "utf8"));
}
