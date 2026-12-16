export function validatePsrPhotos(files, photoTypes, existingCount, policy, {latitude, longitude, capturedAt} = {}) {
  const errors = [];
  const allowed = new Set((policy?.psr_photo_allowed_formats || []).map(value=>String(value).replace(/^\./,'').toLowerCase()));
  const maxBytes = Number(policy?.psr_photo_max_size_mb) * 1024 * 1024;
  const minimum = Number(policy?.psr_photo_min_count);
  const maximum = Number(policy?.psr_photo_max_count);
  const requiredTypes = policy?.psr_photo_required_types || [];
  if (!allowed.size || [...allowed].some(format=>!['jpg','jpeg','png'].includes(format)) ||
      !Number.isFinite(maxBytes) || maxBytes <= 0 || !Number.isInteger(minimum) || minimum < 1 ||
      !Number.isInteger(maximum) || maximum < minimum || !requiredTypes.length) {
    return [{field:'files', index:0, message:'PSR photo rules are not configured for this product. Ask an administrator.'}];
  }
  const selected = Array.from(files || []);
  if (existingCount + selected.length < minimum) errors.push({field:'files',index:0,message:`Upload at least ${minimum} PSR photos in total.`});
  if (existingCount + selected.length > maximum) errors.push({field:'files',index:0,message:`Upload no more than ${maximum} PSR photos in total.`});
  const selectedTypes = new Set();
  selected.forEach((file,index)=>{
    const extension = String(file.name||'').split('.').pop().toLowerCase();
    if (!allowed.has(extension)) errors.push({field:'file',index,message:`${file.name}: only ${[...allowed].map(value=>value.toUpperCase()).join(', ')} files are allowed.`});
    if (file.size === 0) errors.push({field:'file',index,message:'Choose a non-empty photo.'});
    if (file.size > maxBytes) errors.push({field:'file',index,message:`${file.name}: maximum size is ${policy.psr_photo_max_size_mb} MB.`});
    const type = photoTypes[index];
    if (!requiredTypes.includes(type)) errors.push({field:'photo_type',index,message:'Choose a required photo type.'});
    else selectedTypes.add(type);
  });
  for (const type of requiredTypes) if (!selectedTypes.has(type) && !Array.from(policy?.existing_photo_types||[]).includes(type)) {
    errors.push({field:'photo_type',index:0,message:`Add a photo for ${String(type).replaceAll('_',' ')}.`});
  }
  if (policy.psr_photo_geo_tag_required && (!String(latitude??'').trim() || !String(longitude??'').trim() || !Number.isFinite(Number(latitude)) || !Number.isFinite(Number(longitude)) || Math.abs(Number(latitude))>90 || Math.abs(Number(longitude))>180)) errors.push({field:'latitude',index:0,message:'GPS latitude and longitude are required.'});
  if (policy.psr_photo_timestamp_required && !capturedAt) errors.push({field:'captured_at',index:0,message:'Capture date and time are required.'});
  return errors;
}
