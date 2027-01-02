import React from 'react';
export default function CaseIdentityDetails({detail,borrower={}}){
 const values=[['Application ID',detail.application_number],['Customer ID',detail.customer_code??detail.customer_id],['Loan ID',detail.loan_number??detail.loan_id],['Lead ID',detail.lead_number??detail.lead_id],['Customer name',detail.customer_name??borrower.full_name],['Mobile',detail.customer_mobile??detail.mobile??borrower.mobile],['Email',detail.customer_email??detail.email??borrower.email],['Customer type',detail.customer_type??borrower.customer_type]];
 return <dl className="case-info-details">{values.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value??'Not recorded'}</dd></div>)}</dl>;
}
