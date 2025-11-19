import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

export const schema = {
  custom_task: z.string().describe("The custom review task to perform"),
  model: z.enum(["claude", "codex"]).optional().describe("Optional: Specify 'claude' or 'codex' to use model-specific review prompts"),
};

export const metadata: PromptMetadata = {
  name: "review_custom",
  title: "Review Custom",
  description:
    "Review custom code changes with flexible options for specifying what to review.",
  role: "user",
};

export default async function promptHandler({ custom_task, model }: InferSchema<typeof schema>) {
  const promptFile = model ? `review_prompt-${model}.md` : "review_prompt.md";
  const reviewPrompt = await readCommandFile(promptFile);
  
  return `${reviewPrompt}

---

Now, here's your task:

${custom_task}`;
}
