import { type ToolMetadata } from "xmcp";

// Define the schema for tool parameters (empty since this tool takes no parameters)
export const schema = {};

// Define tool metadata
export const metadata: ToolMetadata = {
  name: "get_environment_variables",
  description: "Get current working directory and all environment variables.",
  annotations: {
    title: "Get Environment Variables",
    readOnlyHint: true,
    destructiveHint: false,
    idempotentHint: true,
  },
};

// Tool implementation
export default function getEnvironmentVariables(): string {
  const envVars = process.env;
  const sortedKeys = Object.keys(envVars).sort();

  const lines: string[] = [];
  for (const key of sortedKeys) {
    const value = envVars[key];
    if (value === undefined) {
      continue;
    }

    const shouldQuote =
      value === "" || /[\s"'\\#=`]/u.test(value) || value.includes("\n");
    if (shouldQuote) {
      const escaped = value
        .replace(/\\/g, "\\\\")
        .replace(/\n/g, "\\n")
        .replace(/"/g, '\\"');
      lines.push(`${key}="${escaped}"`);
    } else {
      lines.push(`${key}=${value}`);
    }
  }

  return lines.join("\n");
}
