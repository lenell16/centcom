import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

export const schema = {};

export const metadata: PromptMetadata = {
  name: "deep_plan",
  title: "Deep Planning Mode",
  description:
    "4-step comprehensive planning mode: investigate, clarify, plan, and generate implementation commands.",
  role: "user",
};

export default function promptHandler({}: InferSchema<typeof schema>) {
  return readCommandFile("deep-plan.md");
};


