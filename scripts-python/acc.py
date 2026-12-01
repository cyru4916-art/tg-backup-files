import os
import re
import sys
import httpx
import random
import logging
import time
import webbrowser
import json
from datetime import datetime
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch

# --- Konfigurasi Logging ---
logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# --- Konfigurasi SheerID ---
PROGRAM_ID = '67c8c14f5f17a83b745e3f82'
SHEERID_BASE_URL = 'https://services.sheerid.com'
SCHOOLS = {
    '8387': {
        'id': 8387,
        'idExtended': '8387',
        'name': 'Pennsylvania College of Technology',
        'city': 'Williamsport',
        'state': 'PA',
        'country': 'US',
        'type': 'PENNSYLVANIA',
        'domain': 'gmail.com',
        'latitude': 40.204082,
        'longitude': -76.74168
    }
}
DEFAULT_SCHOOL_ID = '8387'
OUTPUT_FOLDER = 'generated_documents'

# --- Fungsi Utilitas ---

def create_folder(folder_name):
    """Membuat folder jika belum ada."""
    if not os.path.exists(folder_name):
        os.makedirs(folder_name)
        logger.info(f"Folder '{folder_name}' telah dibuat.")

def clear_screen():
    """Membersihkan layar terminal."""
    os.system('cls' if os.name == 'nt' else 'clear')

def parse_verification_id(url: str) -> str | None:
    """Mengambil verificationId dari URL SheerID."""
    match = re.search(r"verificationId=([a-f0-9]+)", url, re.IGNORECASE)
    if match:
        return match.group(1)
    return None

# --- FUNSI BARU: Cek Status Akhir ---

def check_final_status(verification_id: str) -> str | None:
    """Memeriksa status akhir verifikasi."""
    try:
        logger.info("Memeriksa status akhir verifikasi...")
        url = f"{SHEERID_BASE_URL}/rest/v2/verification/{verification_id}"
        with httpx.Client(timeout=30.0) as client:
            response = client.get(url)
            if response.status_code == 200:
                data = response.json()
                return data.get('currentStep', 'UNKNOWN')
            else:
                logger.warning(f"Tidak bisa mendapatkan status akhir. Kode: {response.status_code}")
                return None
    except Exception as e:
        logger.error(f"Gagal memeriksa status akhir: {e}")
        return None

# --- FUNSI BARU: Input Data Manual ---

def get_manual_verification_data() -> dict | None:
    """Mengambil data siswa secara manual dari input pengguna."""
    clear_screen()
    print("--- Input Data Verifikasi Manual ---")
    try:
        school_name = SCHOOLS[DEFAULT_SCHOOL_ID]['name']
        print(f"Sekolah   : {school_name}")
        
        first_name = input("Masukkan Nama Depan: ").strip()
        last_name = input("Masukkan Nama Belakang: ").strip()
        birth_date = input("Masukkan Tanggal Lahir (YYYY-MM-DD): ").strip()
        email = input("Masukkan Email: ").strip()

        if not all([first_name, last_name, birth_date, email]):
            print("❌ Semua field harus diisi.")
            return None

        try:
            date_obj = datetime.strptime(birth_date, '%Y-%m-%d')
            month_name = date_obj.strftime('%B')
            day = date_obj.day
            year = date_obj.year
            birth_date_display = f"{month_name}-{day}-{year}"
        except ValueError:
            print("❌ Format tanggal tidak valid. Gunakan format YYYY-MM-DD.")
            return None

        return {
            "first_name": first_name,
            "last_name": last_name,
            "birth_date": birth_date,
            "birth_date_display": birth_date_display,
            "email": email,
            "school": SCHOOLS[DEFAULT_SCHOOL_ID]
        }
    except Exception as e:
        logger.error(f"Error saat mengambil data manual: {e}")
        return None

# --- FUNSI UTAMA: Generator Tuition Receipt PDF ---

def generate_tuition_receipt_pdf(student_data: dict) -> str | None:
    """Menghasilkan file PDF Tuition Receipt dan mengembalikan path-nya."""
    try:
        create_folder(OUTPUT_FOLDER)
        file_name = f"Tuition_Receipt_{student_data['first_name']}_{student_data['last_name']}_{random.randint(1000, 9999)}.pdf"
        file_path = os.path.join(OUTPUT_FOLDER, file_name)

        c = canvas.Canvas(file_path, pagesize=letter)
        width, height = letter

        y_pos = height - 50
        c.setFont("Helvetica-Bold", 12)
        c.drawString(72, y_pos, student_data['school']['name'])
        c.setFont("Helvetica", 10)
        y_pos -= 15
        c.drawString(72, y_pos, f"({student_data['school']['city']}, {student_data['school']['state']})")
        y_pos -= 12
        c.drawString(72, y_pos, "One College Avenue Williamsport, PA 17701")

        y_pos -= 30
        c.setFont("Helvetica-Bold", 16)
        c.drawCentredString(width / 2, y_pos, "TUITION RECEIPT")

        y_pos -= 40
        c.setFont("Helvetica", 11)
        student_name = f"{student_data['first_name']} {student_data['last_name']}"
        student_id = f"9{random.randint(10000000, 99999999)}"
        
        issue_date = datetime.now().strftime('%B %d, %Y')
        payment_date = datetime.now().strftime('%B %d, %Y')
        
        c.drawString(72, y_pos, f"Student Name: {student_name}")
        y_pos -= 15
        c.drawString(72, y_pos, f"Student ID: {student_id}")
        y_pos -= 15
        c.drawString(72, y_pos, f"Date Issued: {issue_date}")
        y_pos -= 15
        c.drawString(72, y_pos, "Term: Summer 2025")

        y_pos -= 30
        c.setFont("Helvetica-Bold", 11)
        c.drawString(72, y_pos, "Description")
        c.drawString(350, y_pos, "Amount (USD)")
        
        y_pos -= 15
        c.line(72, y_pos, width - 72, y_pos)

        c.setFont("Courier", 10)
        y_pos -= 15
        c.drawString(72, y_pos, "Tuition Fee (12 Credits)")
        c.drawString(450, y_pos, "$1,272.00")
        y_pos -= 12
        c.drawString(72, y_pos, "Student Services Fee")
        c.drawString(450, y_pos, "$529.00")
        y_pos -= 12
        c.drawString(72, y_pos, "Technology Fee")
        c.drawString(450, y_pos, "$3,833.00")
        y_pos -= 12
        c.drawString(72, y_pos, "Lab Fee")
        c.drawString(450, y_pos, "$44.00")

        y_pos -= 15
        c.line(72, y_pos, width - 72, y_pos)

        c.setFont("Helvetica-Bold", 11)
        y_pos -= 15
        c.drawString(72, y_pos, "Total Paid")
        c.drawString(450, y_pos, "$5,678.00")

        y_pos -= 30
        c.setFont("Helvetica", 11)
        c.drawString(72, y_pos, "Payment Method: Credit Card")
        y_pos -= 15
        c.drawString(72, y_pos, f"Payment Date: {payment_date}")

        y_pos -= 40
        c.setFont("Helvetica-Oblique", 9)
        footer_text = f"This is an official receipt issued by {student_data['school']['name']}."
        c.drawString(72, y_pos, footer_text)
        y_pos -= 12
        c.drawString(72, y_pos, "For questions, please contact the Cashier's Office.")
        
        c.save()
        logger.info(f"✅ PDF Tuition Receipt berhasil dibuat: {file_path}")
        return file_path
    except Exception as e:
        logger.error(f"❌ Gagal membuat PDF: {e}")
        return None

# --- Fungsi Generator Data (Untuk Opsi Otomatis) ---

def generate_random_data() -> dict:
    """Menghasilkan data siswa secara acak."""
    logger.info("Menghasilkan data siswa secara acak...")
    first_names = ["James", "Mary", "John", "Patricia", "Robert", "Jennifer", "Michael", "Linda", "William", "Elizabeth"]
    last_names = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez", "Martinez"]
    
    first_name = random.choice(first_names)
    last_name = random.choice(last_names)
    
    digit_count = random.choice([3, 4])
    digits = ''.join([str(random.randint(0, 9)) for _ in range(digit_count)])
    email = f"{first_name.lower()}.{last_name.lower()}{digits}@gmail.com"
    
    year = 2000 + random.randint(0, 5)
    month_num = random.randint(1, 12)
    day = random.randint(1, 28)
    
    birth_date_for_api = f"{year}-{month_num:02d}-{day:02d}"
    month_name = datetime(year, month_num, day).strftime('%B')
    birth_date_for_display = f"{month_name}-{day}-{year}"

    return {
        "first_name": first_name,
        "last_name": last_name,
        "birth_date": birth_date_for_api,
        "birth_date_display": birth_date_for_display,
        "email": email,
        "school": SCHOOLS[DEFAULT_SCHOOL_ID]
    }

# --- Kelas untuk Automasi Penuh SheerID ---

class SheerIDAutomation:
    def __init__(self, verification_id: str):
        self.verification_id = verification_id
        self.http_client = httpx.Client(timeout=60.0)

    def __del__(self):
        if hasattr(self, "http_client"):
            self.http_client.close()

    def submit_data(self, student_data: dict):
        """Mengirimkan data siswa ke SheerID dan mengembalikan hasil."""
        try:
            logger.info("Langkah 1/3: Mengirimkan data siswa...")
            url = f"{SHEERID_BASE_URL}/rest/v2/verification/{self.verification_id}/step/collectStudentPersonalInfo"
            
            device_fingerprint = ''.join(random.choice('0123456789abcdef') for _ in range(32))
            
            payload = {
                "firstName": student_data['first_name'],
                "lastName": student_data['last_name'],
                "birthDate": student_data['birth_date'],
                "email": student_data['email'],
                "phoneNumber": "",
                "organization": {
                    "id": int(student_data['school']['id']),
                    "idExtended": student_data['school']['idExtended'],
                    "name": student_data['school']['name'],
                },
                "deviceFingerprintHash": device_fingerprint,
                "locale": "en-US",
                "metadata": {
                    "marketConsentValue": False,
                    "refererUrl": f"{SHEERID_BASE_URL}/verify/{PROGRAM_ID}/?verificationId={self.verification_id}",
                    "verificationId": self.verification_id,
                    "submissionOptIn": "By submitting the personal information above, I acknowledge that my personal information is being collected under the privacy policy of the business from which I am seeking a discount",
                },
            }
            
            response = self.http_client.post(url, json=payload)
            response.raise_for_status()
            result_data = response.json()
            
            logger.info("✅ Data berhasil dikirim ke SheerID.")
            return {"success": True, "data": result_data}

        except httpx.HTTPStatusError as e:
            error_message = f"API Error (Status {e.response.status_code})"
            try:
                server_error = e.response.json()
                if 'errorIds' in server_error:
                    error_ids = server_error['errorIds']
                    if 'noVerification' in error_ids:
                        error_message = "❌ GAGAL: Link verifikasi tidak valid atau sudah kadaluarsa. Silakan dapatkan link baru."
                    else:
                        error_message += f": {', '.join(error_ids)}"
                elif 'message' in server_error:
                    error_message += f": {server_error['message']}"
            except json.JSONDecodeError:
                error_message += f": {e.response.text}"
            
            logger.error(f"❌ {error_message}")
            return {"success": False, "error": error_message}
            
        except Exception as e:
            logger.error(f"❌ Terjadi kesalahan tak terduga: {e}")
            return {"success": False, "error": str(e)}

    def upload_document(self, file_path: str):
        """Mengunggah dokumen PDF ke SheerID."""
        try:
            logger.info("Langkah 2/3: Mengunggah dokumen...")
            file_size = os.path.getsize(file_path)
            file_name = os.path.basename(file_path)

            doc_url = f"{SHEERID_BASE_URL}/rest/v2/verification/{self.verification_id}/step/docUpload"
            payload = {"files": [{"fileName": file_name, "mimeType": "application/pdf", "fileSize": file_size}]}
            response = self.http_client.post(doc_url, json=payload)
            response.raise_for_status()
            upload_url = response.json()["documents"][0]["uploadUrl"]
            logger.info("✅ URL upload didapatkan.")

            with open(file_path, 'rb') as f:
                file_content = f.read()
            
            headers = {"Content-Type": "application/pdf"}
            upload_response = self.http_client.put(upload_url, content=file_content, headers=headers)
            upload_response.raise_for_status()
            logger.info("✅ Dokumen berhasil diunggah ke server.")
            return True

        except Exception as e:
            logger.error(f"❌ Gagal mengunggah dokumen: {e}")
            return False

    def finalize_verification(self):
        """Menyelesaikan proses verifikasi setelah upload."""
        try:
            logger.info("Langkah 3/3: Menyelesaikan proses verifikasi...")
            url = f"{SHEERID_BASE_URL}/rest/v2/verification/{self.verification_id}/step/completeDocUpload"
            response = self.http_client.post(url, json={})
            response.raise_for_status()
            final_data = response.json()
            logger.info("✅ Proses verifikasi selesai.")
            return {"success": True, "status": final_data.get('currentStep'), "data": final_data}
        except Exception as e:
            logger.error(f"❌ Gagal menyelesaikan verifikasi: {e}")
            return {"success": False, "error": str(e)}

# --- FUNSI UNTUK MEMPROSES SATU LINK (SUDAH DIPERBAIKI) ---

def process_single_link(verification_id: str, student_data: dict, link_number: int = 1):
    """Fungsi untuk menangani proses satu link dari awal hingga akhir."""
    print(f"\n✅ Verification ID ditemukan untuk Link {link_number}: {verification_id}")

    print(f"\n--- Data yang akan digunakan untuk Link {link_number} ---")
    print(f"Sekolah      : {student_data['school']['name']}")
    print(f"Nama Depan   : {student_data['first_name']}")
    print(f"Nama Belakang: {student_data['last_name']}")
    print(f"Tanggal Lahir: {student_data['birth_date_display']}")
    print(f"Email        : {student_data['email']}")
    print("-"*40)
    
    pdf_path = generate_tuition_receipt_pdf(student_data)
    if not pdf_path:
        print("❌ Gagal membuat dokumen PDF, proses dibatalkan.")
        return False
    
    logger.info(f"Menunggu 10 detik sebelum memproses Link {link_number}...")
    for i in range(10, 0, -1):
        sys.stdout.write(f"\rMelanjutkan dalam... {i} detik")
        sys.stdout.flush()
        time.sleep(1)
    sys.stdout.write("\rMelanjutkan proses...          \n")
    sys.stdout.flush()
    
    automation = SheerIDAutomation(verification_id)
    
    result = automation.submit_data(student_data)
    if not result['success']:
        print(f"\n❌ Gagal memproses Link {link_number}. Alasan: {result.get('error')}")
        return False

    if not automation.upload_document(pdf_path):
        print(f"\n❌ Gagal mengunggah dokumen untuk Link {link_number}.")
        return False

    final_result = automation.finalize_verification()
    if final_result['success']:
        print(f"\n✅ Proses untuk Link {link_number} SELESAI!")
        print(f"Status Awal: {final_result.get('status', 'UNKNOWN').upper()}")
        
        # --- PERBAIKAN: Jeda 30 detik dan cek status akhir ---
        print("\nMenunggu 30 detik untuk memeriksa status akhir...")
        for i in range(30, 0, -1):
            sys.stdout.write(f"\rMemeriksa dalam... {i} detik")
            sys.stdout.flush()
            time.sleep(1)
        sys.stdout.write("\rMemeriksa status akhir...          \n")
        sys.stdout.flush()

        final_status = check_final_status(verification_id)

        if final_status:
            if final_status.upper() == 'APPROVED':
                print("✅ Verifikasi BERHASIL di-APPROVE!")
            else:
                print(f"ℹ️ Verifikasi masih dalam proses. Status saat ini: {final_status.upper()}")
        else:
            print("❌ Gagal memeriksa status akhir. Silakan cek secara manual.")
        
        return True
    else:
        print(f"\n❌ Gagal menyelesaikan verifikasi untuk Link {link_number}. Alasan: {final_result.get('error')}")
        return False

# --- Fungsi Utama (SUDAH DIPERBAIKI) ---

def main():
    """Fungsi utama untuk menjalankan alur kerja."""
    clear_screen()
    print("="*60)
    print("      SheerID Full Automation (Otomatis & Manual)")
    print("="*60)
    print("Pilih opsi:")
    print("  1. Proses Satu Link (Data Otomatis)")
    print("  2. Proses Dua Link (Data Otomatis)")
    print("  3. Proses Link dengan Data Manual")
    print("-"*50)

    choice = input("Masukkan pilihan Anda (1/2/3): ").strip()

    if choice == '1':
        url = input("Masukkan Link Verifikasi SheerID: ").strip()
        verification_id = parse_verification_id(url)
        if verification_id:
            student_data = generate_random_data()
            process_single_link(verification_id, student_data)
        else:
            print("\n❌ GAGAL: Link tidak valid.")

    elif choice == '2':
        url1 = input("Masukkan Link Verifikasi ke-1: ").strip()
        vid1 = parse_verification_id(url1)
        url2 = input("Masukkan Link Verifikasi ke-2: ").strip()
        vid2 = parse_verification_id(url2)

        if not vid1 or not vid2:
            print("\n❌ GAGAL: Salah satu atau kedua link tidak valid.")
            input("\nTekan Enter untuk keluar.")
            return

        student_data1 = generate_random_data()
        success1 = process_single_link(vid1, student_data1, link_number=1)
        if not success1:
            input("\nGagal memproses link pertama. Tekan Enter untuk keluar.")
            return

        while True:
            confirm = input("\nApakah Anda sudah melihat hasil untuk link pertama? (ketik 'ya' untuk lanjut): ").lower().strip()
            if confirm == 'ya':
                break
            print("Input tidak valid. Silakan ketik 'ya' untuk melanjutkan.")
        
        print("\n" + "="*60)
        print("         MEMPROSES LINK KE-2")
        print("="*60)
        student_data2 = generate_random_data()
        process_single_link(vid2, student_data2, link_number=2)

    elif choice == '3':
        url = input("Masukkan Link Verifikasi SheerID: ").strip()
        verification_id = parse_verification_id(url)
        if verification_id:
            student_data = get_manual_verification_data()
            if student_data:
                process_single_link(verification_id, student_data)
        else:
            print("\n❌ GAGAL: Link tidak valid atau data tidak lengkap.")

    else:
        print("\n❌ Pilihan tidak valid. Silakan coba lagi.")

    print("\n" + "="*60)
    input("Proses selesai. Tekan Enter untuk keluar.")


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nProgram dihentikan oleh pengguna. Sampai jumpa!")
        sys.exit()