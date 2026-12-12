"use client";

import { usePathname } from "next/navigation";
import { PageSkeleton } from "@/components/PageNavigation";

export default function Loading() {
  return <PageSkeleton path={usePathname()} />;
}
