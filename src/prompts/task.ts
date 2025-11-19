import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import path from "node:path";
import { readFile } from "../utils/command-reader";

// Define the schema for prompt parameters
export const schema = {
  task_slug: z.string().describe("The slug/name of the task file to read"),
};

export const metadata: PromptMetadata = {
  name: "task",
  title: "Task Prompt",
  description: "Create a new task by reading a task file from the project.",
  role: "user",
};

const getProjectRoot = (): string | null => {
  // Try environment variables in order of preference (matching Python implementation)
  return (
    process.env.PROJECT_ROOT ||
    process.env.WORKSPACE_FOLDER_PATHS ||
    process.env.PWD ||
    null
  );
};

const safeReadTaskFile = async (taskSlug: string): Promise<string> => {
  const projectRoot = getProjectRoot();

  if (projectRoot === null) {
    return "Error: PROJECT_ROOT environment variable is not set";
  }

  const taskPath = path.join(projectRoot, ".ai", "task", `${taskSlug}.md`);

  try {
    return await readFile(taskPath);
  } catch (error) {
    return `Project root: ${process.env.PROJECT_ROOT}\nWorkspace folder paths: ${process.env.WORKSPACE_FOLDER_PATHS}\nCurrent working directory: ${process.env.PWD}\nError reading task file at ${taskPath}: ${String(error)}`;
  }
};

export default function promptHandler({ task_slug }: InferSchema<typeof schema>) {
  return safeReadTaskFile(task_slug);
}
