# StageMix AI V1.4 — ทดลองระบบเล่น 2-channel

## เปิดใช้งาน
- เปิด `index.html` ผ่าน GitHub Pages เมื่อเปิดใช้งาน Pages สำหรับ repository แล้ว หรือเปิดไฟล์ HTML จากโฮสต์ HTTPS
- URL ไฟล์ต้นฉบับ: https://raw.githubusercontent.com/pachnasak1-png/Acoustic-Studio-Test/main/stagemix-ai-v1-4/index.html

## สิ่งที่มีในรุ่นนี้
- โหลดไฟล์ Stem: Vocals, Drums, Bass, Other
- ปรับระดับเสียงและ Mute ราย Stem
- สร้าง/นำเข้าไฟล์ Song Pack นามสกุล .stagemix (ZIP แบบ STORE)
- เก็บเพลงใน IndexedDB ของเบราว์เซอร์
- จัด Setlist ชั่วคราวในหน้าเว็บ
- Click และ Count-in แยก Gain ก่อนรวมเข้าช่อง Cue
- Master volume และ Fade in/out
- แยก Backing ไป channel L และ Cue ไป channel R ของ stereo destination

## ข้อจำกัดที่ทราบ
- การแยก L/R เป็นเพียงสองช่องของ USB stereo output ไม่ใช่ output อิสระ 3 หรือ 4 ช่อง
- รายการ FM10 / XTONE เป็นโปรไฟล์บันทึกว่ากำลังทดสอบรุ่นใด ไม่ได้สั่ง Safari เปลี่ยน output
- Safari บน iPad ที่ทดสอบก่อนหน้านี้ไม่มี `setSinkId()` และรายงาน destination 2 channels
- Tempo ใช้ playbackRate จึงเปลี่ยน pitch ตาม BPM
- Song Pack ZIP ในรุ่นนี้ใช้ STORE (ไม่บีบอัด) เพื่อให้ parser ภายในอ่านได้โดยไม่ใช้ไลบรารีภายนอก
- Setlist ยังไม่ถูกบันทึกถาวรเมื่อปิดหน้าเว็บ
- ยังไม่ได้ทดสอบเสียงจริงบน iPad / FM10 / XTONE และไม่ควรใช้แสดงสดจนกว่าจะผ่านการทดสอบ

## แผนทดสอบเมื่อกลับถึงอุปกรณ์
1. เปิดหน้าเว็บบน iPad Safari ผ่าน HTTPS
2. ต่อ FM10 เป็นอุปกรณ์หลัก แล้วกดตรวจสอบ Safari
3. โหลดเพลงทดสอบที่มี Stem อย่างน้อย 2 แทรค
4. ตรวจว่า Backing ออก L และ Click/Count-in ออก R ตามการต่อจริง
5. ปรับ Click และ Count-in แยกกันระหว่างเล่น
6. หยุด/พัก/เล่นต่อ และตรวจว่าจังหวะ Click กลับมาตรง
7. ทำซ้ำด้วย XTONE 3 เป็นอุปกรณ์หลัก
8. หาก XTONE ไม่เสถียร ให้ใช้ FM10 โดยไม่ต้องแก้ Song Pack

