const fs = require("fs");
const crypto = require("crypto");

const outputPath = process.argv[2] || "/tmp/hooklight-app-credential.json";
const user = process.env.DB_POSTGRESDB_USER;
const password = process.env.DB_POSTGRESDB_PASSWORD;

if (!user || !password) {
  throw new Error("Missing n8n PostgreSQL environment variables");
}

const credential = [{
  id: crypto.randomBytes(12).toString("base64url").slice(0, 16),
  name: "PostgreSQL Hooklight App Production",
  type: "postgres",
  data: {
    host: "postgres",
    database: "hooklight_app",
    user,
    password,
    port: 5432,
    ssl: "disable",
    maxConnections: 100,
    allowUnauthorizedCerts: false,
    sshTunnel: false,
  },
}];

fs.writeFileSync(outputPath, JSON.stringify(credential), { mode: 0o600 });
console.log("credential_import_file_ready");
