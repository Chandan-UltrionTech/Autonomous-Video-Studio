import { z } from "zod";

export const inlineRenameSchema = z.object({
  value: z
    .string()
    .transform((v) => v.trim())
    .refine((v) => v.length >= 1, "Enter a non-empty name.")
    .refine((v) => v.length <= 160, "Keep the name under 160 characters."),
});

export const loginSchema = z.object({
  workspace: z.string().trim().min(1, "Enter your workspace slug or leave the workspace default."),
  email: z.string().trim().email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});

export const createProjectSchema = z.object({
  name: z
    .string()
    .transform((v) => v.trim())
    .refine((v) => v.length >= 1 && v.length <= 120, "Enter a project name (1–120 characters)."),
  brief: z.string().max(4000).default(""),
  audience: z.string().max(240).default(""),
  language: z.string().min(2).max(16).default("en"),
  style_id: z
    .enum(["motion_graphics", "mascot", "doodle", "comics", "animated_documentary", "custom"])
    .default("motion_graphics"),
  budget_cents: z.number().int().min(0).max(1_000_000).default(2500),
});

export const inviteMemberSchema = z.object({
  email: z.string().trim().email("Enter a valid team member email."),
  password: z.string().min(12, "Temporary password must be at least 12 characters."),
  roles: z
    .array(z.enum(["admin", "producer", "reviewer", "publisher", "viewer"]))
    .min(1, "Select at least one workspace role."),
});
