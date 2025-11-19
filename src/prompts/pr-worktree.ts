import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

// Define the schema for prompt parameters
export const schema = {};

export const metadata: PromptMetadata = {
  name: "pr_worktree",
  title: "PR Worktree Creator",
  description: "Create a new DS9 worktree for an open GitHub pull request.",
  role: "user",
};

export default function promptHandler({ }: InferSchema<typeof schema>) {
  return readCommandFile("pr-worktree.md");
}
