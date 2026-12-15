import { cn } from "../../lib/cn";
import { PRODUCT_NAME } from "../../branding";

interface BrandLogoProps {
  size: number;
  className?: string;
  label?: string;
}

/** Pass an empty label when adjacent text or the parent control already names the studio. */
export function BrandLogo({ size, className, label = PRODUCT_NAME }: BrandLogoProps) {
  return (
    <img
      src={`${import.meta.env.BASE_URL}logo.svg`}
      alt={label}
      width={size}
      height={size}
      className={cn("block aspect-square shrink-0", className)}
    />
  );
}
