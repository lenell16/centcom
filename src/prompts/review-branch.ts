import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

export const schema = {
  branch: z.string().describe("The target branch to compare against"),
  model: z.enum(["claude", "codex"]).optional().describe("Optional: Specify 'claude' or 'codex' to use model-specific review prompts"),
};

export const metadata: PromptMetadata = {
  name: "review_branch",
  title: "Review Branch",
  description:
    "Review code changes compared to a target branch, identifying bugs and issues introduced in the changes.",
  role: "user",
};

export default async function promptHandler({ branch, model }: InferSchema<typeof schema>) {
  const promptFile = model ? `review_prompt-${model}.md` : "review_prompt.md";
  const reviewPrompt = await readCommandFile(promptFile);
  
  return `${reviewPrompt}

---

Now, here's your task: Review the code changes against the base branch '${branch}'. Start by finding the merge base between the current branch and ${branch}'s upstream e.g. (\`git merge-base HEAD "$(git rev-parse --abbrev-ref "${branch}@{upstream}")"\`), then run \`git diff\` against that SHA to see what changes we would merge into the ${branch} branch. Provide prioritized, actionable findings.`;
}
