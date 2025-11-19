import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

// Define the schema for prompt parameters
export const schema = {};

export const metadata: PromptMetadata = {
  name: "jira_worktree",
  title: "Jira Worktree Creator",
  description: "Create a new DS9 worktree branch from a Jira ticket with automatic shared file linking.",
  role: "user",
};

export default function promptHandler({ }: InferSchema<typeof schema>) {
  return readCommandFile("jira-worktree.md");
}
