// The intake form uses a checkbox, while the case workspace uses Yes/No.
// Display both existing formats correctly without changing the stored value
// merely because the user switched screens (which could trigger reapproval).
export function salaryAccountChoice(value) {
  if(value===true||value===1)return 'Yes';
  if(value===false||value===0)return 'No';
  if(typeof value!=='string')return '';
  const text=value.trim().toLowerCase();
  if(['yes','true','1'].includes(text))return 'Yes';
  if(['no','false','0'].includes(text))return 'No';
  return '';
}

export function salaryAccountSaveValue(value, previous) {
  const choice=salaryAccountChoice(value);
  return choice&&choice===salaryAccountChoice(previous)?previous:value;
}
