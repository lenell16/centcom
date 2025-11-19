import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";
import { execSync } from "child_process";

export const schema = {
  commitSha: z.string().describe("The commit SHA (short or long form) to review"),
  model: z.enum(["claude", "codex"]).optional().describe("Optional: Specify 'claude' or 'codex' to use model-specific review prompts"),
};

export const metadata: PromptMetadata = {
  name: "review_commit",
  title: "Review Commit",
  description:
    "Review a specific commit, analyzing the changes for bugs, security issues, and maintainability concerns.",
  role: "user",
};

export default async function promptHandler({ commitSha, model }: InferSchema<typeof schema>) {
  const promptFile = model ? `review_prompt-${model}.md` : "review_prompt.md";
  const reviewPrompt = await readCommandFile(promptFile);
  
  // Get workspace path from environment variable
  const workspacePath = process.env.WORKSPACE_FOLDER_PATHS?.split(':')[0];
  
  if (!workspacePath) {
    throw new Error("No workspace path found in WORKSPACE_FOLDER_PATHS environment variable");
  }
  
  // Get git commit information - works with both short and long SHA
  let longHash: string;
  let shortHash: string;
  let subject: string;
  
  try {
    const gitOutput = execSync(
      `git show -s --format="%H|%h|%s" ${commitSha}`,
      { cwd: workspacePath, encoding: 'utf-8' }
    ).trim();
    
    const parts = gitOutput.split('|');
    longHash = parts[0];
    shortHash = parts[1];
    subject = parts[2];
  } catch (error) {
    throw new Error(`Failed to get git commit info: ${error instanceof Error ? error.message : String(error)}`);
  }
  
  return `${reviewPrompt}

---

Now, here's your task: Review the code changes introduced by commit ${shortHash} ("${subject}"). Provide prioritized, actionable findings.`;
}
