// Keep the existing account JSON payload, without changing payout routing.
export const bankSelectionFields=['primary_account','amount_to_be_credited'];
export const isSelected=value=>value===true||String(value).toLowerCase()==='yes';
export function chooseBankAccount(rows,index,value){
 const yes=isSelected(value);
 const next=rows.map((row,i)=>i===index||yes?{...row,primary_account:i===index&&yes?'Yes':'No',amount_to_be_credited:i===index&&yes?'Yes':'No'}:row);
 return yes?[next[index],...next.filter((_,i)=>i!==index)]:next;
}
export function validBankSelection(rows){
 return rows.every(row=>isSelected(row.primary_account)===isSelected(row.amount_to_be_credited))&&rows.filter(row=>isSelected(row.primary_account)).length<=1;
}

export const sortBankAccounts=rows=>[...rows].sort((a,b)=>Number(isSelected(b.primary_account)&&isSelected(b.amount_to_be_credited))-Number(isSelected(a.primary_account)&&isSelected(a.amount_to_be_credited)));
