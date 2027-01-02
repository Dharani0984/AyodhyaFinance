export const queryRoles=['SM','BM','PREOPS','CREDIT','CREDIT_ANALYST','CREDIT_MANAGER','PRESANCTION','SANCTION','POSTOPS','QC','DISBURSEMENT'];
export const queryRoleLabel=role=>({CREDIT:'Credit (team)',CREDIT_ANALYST:'Credit Analyst',CREDIT_MANAGER:'Credit Manager'}[role]||role);
