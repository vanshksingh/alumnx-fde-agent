export const CATEGORY_BADGE_CLASSES: Record<string, string> = {
  'Programs & Courses':
    'bg-emerald-50 text-emerald-700 border border-emerald-200/70 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800/60',
  'Job Opportunities':
    'bg-sky-50 text-sky-700 border border-sky-200/70 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800/60',
  'Career Guidance':
    'bg-indigo-50 text-indigo-700 border border-indigo-200/70 dark:bg-indigo-950/50 dark:text-indigo-300 dark:border-indigo-800/60',
  'Admission & Cohorts':
    'bg-amber-50 text-amber-800 border border-amber-200/70 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800/60',
  'Projects & Success Stories':
    'bg-teal-50 text-teal-700 border border-teal-200/70 dark:bg-teal-950/50 dark:text-teal-300 dark:border-teal-800/60',
  'General Inquiry':
    'bg-slate-100 text-slate-600 border border-slate-200/70 dark:bg-[#202c33] dark:text-slate-300 dark:border-[#2a3942]',
  Others:
    'bg-slate-100 text-slate-600 border border-slate-200/70 dark:bg-[#202c33] dark:text-slate-300 dark:border-[#2a3942]',
};

export function getCategoryBadgeClass(category?: string | null): string {
  if (!category) return CATEGORY_BADGE_CLASSES['Others'];
  return CATEGORY_BADGE_CLASSES[category] || CATEGORY_BADGE_CLASSES['Others'];
}
