import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

export const schema = {
  model: z.enum(["claude", "codex"]).optional().describe("Optional: Specify 'claude' or 'codex' to use model-specific review prompts"),
};

export const metadata: PromptMetadata = {
  name: "review_uncommitted",
  title: "Review Uncommitted",
  description:
    "Review uncommitted changes in the working directory, catching issues before they are committed.",
  role: "user",
};

export default async function promptHandler({ model }: InferSchema<typeof schema>) {
  const promptFile = model ? `review_prompt-${model}.md` : "review_prompt.md";
  const reviewPrompt = await readCommandFile(promptFile);
  
  return `${reviewPrompt}

---

Now, here's your task: Review the current code changes (staged, unstaged, and untracked files) and provide prioritized findings.`;
}
