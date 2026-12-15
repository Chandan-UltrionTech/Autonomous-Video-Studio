import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff, Lock } from "lucide-react";
import { request, type Identity } from "../../lib/api-client";
import { presentError } from "../../lib/error-messages";
import { loginSchema } from "../../lib/validation";
import { PRODUCT_NAME } from "../../branding";
import { BrandLogo } from "../../design-system/components/BrandLogo";
import { Button } from "../../design-system/components/Button";
import { Input } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";
import { FormField } from "../../design-system/patterns/FormField";
import { useSession } from "../../app/providers";

interface LoginFormValues {
  workspace: string;
  email: string;
  password: string;
}

export function LoginPage() {
  const { refreshSession } = useSession();
  const [showPassword, setShowPassword] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);

  useEffect(() => {
    document.title = PRODUCT_NAME;
  }, []);

  const form = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      workspace: "default",
      email: "",
      password: "",
    },
  });

  const onSubmit = async (values: LoginFormValues) => {
    setServerError(null);
    try {
      await request<Identity>("/auth/login", {
        method: "POST",
        body: {
          workspace: values.workspace.trim(),
          email: values.email.trim(),
          password: values.password,
        },
      });
      await refreshSession();
    } catch (err) {
      const pres = presentError(err);
      setServerError(pres.explanation);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[var(--color-canvas)] px-4 py-10">
      <div className="w-full max-w-[440px] space-y-6">
        <div className="flex items-center gap-3">
          <BrandLogo size={64} label="" />
          <div>
            <h1 className="text-[22px] leading-[1.2] font-semibold text-[var(--color-text)]">
              {PRODUCT_NAME}
            </h1>
            <p className="text-[14px] text-[var(--color-text-muted)]">
              Creative control room sign in
            </p>
          </div>
        </div>

        <Surface padded="lg">
          <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="space-y-4">
            <FormField
              label="Workspace ID"
              helper="Use default unless your administrator gave you a workspace slug."
              error={form.formState.errors.workspace?.message}
            >
              {({ id, describedBy, hasError }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  hasError={hasError}
                  autoComplete="organization"
                  {...form.register("workspace")}
                />
              )}
            </FormField>

            <FormField
              label="Email"
              error={form.formState.errors.email?.message}
            >
              {({ id, describedBy, hasError }) => (
                <Input
                  id={id}
                  type="email"
                  aria-describedby={describedBy}
                  hasError={hasError}
                  autoComplete="email"
                  placeholder="creator@company.com"
                  {...form.register("email")}
                />
              )}
            </FormField>

            <FormField
              label="Password"
              error={form.formState.errors.password?.message}
            >
              {({ id, describedBy, hasError }) => (
                <div className="relative flex items-center">
                  <Input
                    id={id}
                    type={showPassword ? "text" : "password"}
                    aria-describedby={describedBy}
                    hasError={hasError}
                    autoComplete="current-password"
                    className="pr-11"
                    {...form.register("password")}
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-1.5 inline-flex h-8 w-8 items-center justify-center rounded-[6px] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] cursor-pointer"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              )}
            </FormField>

            {serverError ? (
              <div
                role="alert"
                className="rounded-[8px] border border-[#e9bcbc] bg-[var(--color-danger-soft)] px-3 py-2.5 text-[13px] text-[var(--color-danger-ink)]"
              >
                {serverError}
              </div>
            ) : null}

            <Button
              type="submit"
              variant="primary"
              size="lg"
              pending={form.formState.isSubmitting}
              pendingText="Signing in..."
              className="w-full"
            >
              <Lock className="h-4 w-4" aria-hidden="true" />
              <span>Sign in to studio</span>
            </Button>
          </form>
        </Surface>
      </div>
    </div>
  );
}
