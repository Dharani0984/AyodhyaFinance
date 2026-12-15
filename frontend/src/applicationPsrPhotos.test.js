import {describe,expect,it} from 'vitest';
import {validatePsrPhotos} from './applicationPsrPhotos';

const policy={psr_photo_allowed_formats:['jpg','jpeg','png'],psr_photo_max_size_mb:5,psr_photo_min_count:3,
  psr_photo_max_count:10,psr_photo_geo_tag_required:true,psr_photo_timestamp_required:true,
  psr_photo_required_types:['house','business','selfie_with_customer']};
const image=(name,size=10)=>({name,size,type:'image/jpeg'});

describe('PSR photo policy',()=>{
  it('accepts configured photo set with required types and capture metadata',()=>{
    expect(validatePsrPhotos([image('house.jpg'),image('business.jpeg'),image('selfie.png')],
      ['house','business','selfie_with_customer'],0,policy,{latitude:'17.4',longitude:'78.4',capturedAt:'2026-12-15T12:00'})).toEqual([]);
  });
  it('returns per-photo format and size errors plus missing capture metadata',()=>{
    const failures=validatePsrPhotos([image('house.gif',6*1024*1024)],['house'],0,policy,{});
    expect(failures.some(item=>item.field==='file'&&item.index===0&&item.message.includes('only'))).toBe(true);
    expect(failures.some(item=>item.field==='file'&&item.index===0&&item.message.includes('5 MB'))).toBe(true);
    expect(failures.some(item=>item.field==='captured_at')).toBe(true);
  });
});
