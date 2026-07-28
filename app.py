from flask import Flask, render_template, request, send_from_directory, redirect, session, flash, url_for, jsonify
import os
import numpy as np
from tensorflow.keras.models import load_model
from tensorflow.keras.applications.efficientnet import preprocess_input
from werkzeug.utils import secure_filename
from healthy_recipes import healthy_recipes
import sys
from datetime import datetime
from datetime import timedelta
from PIL import Image
import pickle
from db import db, cursor
from flask_mysqldb import MySQL
from flask_bcrypt import Bcrypt
from MySQLdb.cursors import DictCursor

app = Flask(__name__)
app.permanent_session_lifetime = timedelta(hours=2)
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg'}
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

#inisialisasi password hash
app.secret_key = 'nutrisnap_secret_key'
bcrypt = Bcrypt(app)

#--konksi mysql DB--
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''
app.config['MYSQL_DB'] = 'nutrisnap_db'
mysql = MySQL(app)


# === Load Model ===
try:
    model = load_model('model_makanan_fleksibel_final.h5')
except Exception as e:
    sys.exit(f"Gagal memuat model: {e}")

# === Load Class Indices ===
try:
    with open('class_labels.pkl', 'rb') as f:
        class_indices = pickle.load(f)
    idx_to_class = {v: k for k, v in class_indices.items()}
except Exception as e:
    sys.exit(f"Gagal memuat class_labels.pkl: {e}")

# =========================================
# LABEL CNN -> NAMA DATABASE
# =========================================
LABEL_MAPPING = {

    "Gado_gado": "Gado-gado",

    "Mie_goreng": "Mie Goreng",

    "Nasi_goreng": "Nasi Goreng",

    "Rendang": "Rendang sapi masakan",

    "Burger": "Beef Burger",

    "Gudeg": "Gudeg",

    "Kentang_goreng": "Kentang goreng"

}

VARIANT_MAPPING = {

    "Bakso": "Bakso",

    "Sate": "Sate",

    "Pizza": "Pizza",

    "Donut": "Donut",

    "Sandwich": "Sandwich"

}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def generate_unique_filename(filename):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    base, ext = os.path.splitext(filename)
    return f"{base[:50]}_{timestamp}{ext}"

def preprocess_image(filepath):
    try:
        img = Image.open(filepath).convert('RGB')
        img = img.resize((224, 224))
        img_array = np.array(img)
        img_array = preprocess_input(img_array)
        return np.expand_dims(img_array, axis=0)
    except Exception as e:
        raise ValueError(f"Gagal memproses gambar: {str(e)}")

@app.route('/')
def home():

    if 'admin_id' in session:
        return redirect('/admin/dashboard')
    
    return render_template('landing.html')

@app.route('/artikel')
def artikel():

    if 'admin_id' in session:
        return redirect('/admin/dashboard')
    
    return render_template('artikel.html')

@app.route('/kalori')
def kalori():

    if 'admin_id' in session:
        return redirect('/admin/dashboard')
    
    return render_template('kalori.html')

@app.route('/pemantauan_gizi')
def pemantauan_gizi():

    if 'user_id' not in session:
        return redirect('/login')

    tanggal = request.args.get(
        'tanggal',
        datetime.now().strftime('%Y-%m-%d')
    )
    tanggal_obj = datetime.strptime(
    tanggal,
    '%Y-%m-%d'
    )

    hari_indonesia = [
        'Senin',
        'Selasa',
        'Rabu',
        'Kamis',
        'Jumat',
        'Sabtu',
        'Minggu'
    ]

    hari_aktif = hari_indonesia[
        tanggal_obj.weekday()
    ]

    bulan_indonesia = {
    1: 'Januari',
    2: 'Februari',
    3: 'Maret',
    4: 'April',
    5: 'Mei',
    6: 'Juni',
    7: 'Juli',
    8: 'Agustus',
    9: 'September',
    10: 'Oktober',
    11: 'November',
    12: 'Desember'
}
    today = datetime.now().date()

    selected_date = tanggal_obj.date()

    selisih_hari = (
        selected_date - today
    ).days

    tanggal_indonesia = (
        f"{tanggal_obj.day} "
        f"{bulan_indonesia[tanggal_obj.month]} "
        f"{tanggal_obj.year}"
    )

    if selisih_hari == 0:

        label_hari = 'Hari ini'

    elif selisih_hari == -1:

        label_hari = 'Kemarin'

    elif selisih_hari == 1:

        label_hari = 'Besok'

    else:

        label_hari = hari_indonesia[
            tanggal_obj.weekday()
        ]

    minggu = []

# =================================
# CEK TANGGAL YANG SUDAH ADA KONSUMSI
# =================================
    cur = mysql.connection.cursor(DictCursor)

    query_tanggal = """
    SELECT DISTINCT tanggal
    FROM konsumsi
    WHERE id_pengguna = %s
    """

    cur.execute(query_tanggal, (
        session['user_id'],
    ))

    tanggal_terisi = [
        str(item['tanggal'])
        for item in cur.fetchall()
    ]


   # =================================
# AWAL MINGGU DARI TANGGAL YANG DIPILIH
# =================================
    awal_minggu = tanggal_obj - timedelta(
        days=tanggal_obj.weekday()
    )

    for i in range(7):

        hari = awal_minggu + timedelta(days=i)

        tanggal_hari = hari.strftime('%Y-%m-%d')

        minggu.append({

            'nama': hari_indonesia[
                hari.weekday()
            ],

            'tanggal': tanggal_hari,

            'sudah_isi':
            tanggal_hari in tanggal_terisi,

            'aktif':
            tanggal_hari == tanggal

        })

    query = """
    SELECT
        k.id_konsumsi,
        k.waktu_makan,
        k.jumlah,
        n.nama_makanan,
        n.kalori,
        n.lemak,
        n.protein,
        n.karbohidrat
    FROM konsumsi k
    JOIN nutrisi_makanan n
    ON k.id_makanan = n.id_makanan
    WHERE k.id_pengguna = %s
    AND k.tanggal = %s
    ORDER BY k.id_konsumsi DESC
    """

    cur.execute(query, (
        session['user_id'],
        tanggal
    ))
    data = cur.fetchall()

    cur.close()

    # =================================
    # LIST PER WAKTU MAKAN
    # =================================
    makan_pagi = []
    makan_siang = []
    makan_malam = []
    camilan = []

    # =================================
    # TOTAL SEMUA NUTRISI
    # =================================
    total_kalori = 0
    total_lemak = 0
    total_protein = 0
    total_karbohidrat = 0

    # =================================
    # LOOP DATA
    # =================================
    for item in data:

        jumlah = float(item['jumlah'])

        kalori = float(item['kalori'] or 0) * jumlah / 100
        lemak = float(item['lemak'] or 0) * jumlah / 100
        protein = float(item['protein'] or 0) * jumlah / 100
        karbohidrat = float(item['karbohidrat'] or 0) * jumlah / 100

        makanan = {
        'id_konsumsi': item['id_konsumsi'],
        'nama': item['nama_makanan'],
        'jumlah': jumlah,

    # HASIL SESUAI KONSUMSI USER
    'kalori': kalori,
    'lemak': lemak,
    'protein': protein,
    'karbohidrat': karbohidrat,

    # DATA ASLI PER 100 GRAM
    'kalori_asli': str(float(item['kalori'] or 0)),
    'lemak_asli': str(float(item['lemak'] or 0)),
    'protein_asli': str(float(item['protein'] or 0)),
    'karbohidrat_asli': str(float(item['karbohidrat'] or 0))
    }
        # TOTAL SEMUA
        total_kalori += makanan['kalori']
        total_lemak += makanan['lemak']
        total_protein += makanan['protein']
        total_karbohidrat += makanan['karbohidrat']

        # MASUKKAN KE WAKTU MAKAN
        if item['waktu_makan'] == 'pagi':
            makan_pagi.append(makanan)

        elif item['waktu_makan'] == 'siang':
            makan_siang.append(makanan)

        elif item['waktu_makan'] == 'malam':
            makan_malam.append(makanan)

        else:
            camilan.append(makanan)

    # =================================
    # TOTAL PER WAKTU MAKAN
    # =================================
    total_pagi = sum(item['kalori'] for item in makan_pagi)

    total_siang = sum(item['kalori'] for item in makan_siang)

    total_malam = sum(item['kalori'] for item in makan_malam)

    total_camilan = sum(item['kalori'] for item in camilan)

    # =================================
    # DICTIONARY KONSUMSI
    # =================================
    konsumsi = {
        'pagi': makan_pagi,
        'siang': makan_siang,
        'malam': makan_malam,
        'camilan': camilan
    }

    # =================================
    # RINGKASAN
    # =================================
    # =================================
    # =================================
    # AMBIL DATA USER
    # =================================
    cur = mysql.connection.cursor(DictCursor)

    query_user = """
    SELECT * FROM pengguna
    WHERE id_pengguna = %s
    """

    cur.execute(query_user, (session['user_id'],))

    user = cur.fetchone()

    cur.close()

    # =========================
    # HITUNG BMR
    # =========================
    usia = int(user['usia'])
    jenis_kelamin = user['jenis_kelamin']
    berat_badan = float(user['berat_badan'])
    tinggi_badan = int(user['tinggi_badan'])
    aktivitas = user['aktivitas']

    # BMR
    if jenis_kelamin == 'Laki-laki':

        bmr = (
            65 +
            (13.7 * berat_badan) +
            (5 * tinggi_badan) -
            (6.8 * usia)
        )

    elif jenis_kelamin == 'Perempuan':

        bmr = (
            655 +
            (9.6 * berat_badan) +
            (1.8 * tinggi_badan) -
            (4.7 * usia)
        )

    # =========================
    # HITUNG TDEE
    # =========================

    if jenis_kelamin == 'Laki-laki':

        if aktivitas == 'sangat_ringan':
            faktor_aktivitas = 1.30

        elif aktivitas == 'ringan':
            faktor_aktivitas = 1.65

        elif aktivitas == 'sedang':
            faktor_aktivitas = 1.76

        elif aktivitas == 'berat':
            faktor_aktivitas = 2.10

    elif jenis_kelamin == 'Perempuan':

        if aktivitas == 'sangat_ringan':
            faktor_aktivitas = 1.30

        elif aktivitas == 'ringan':
            faktor_aktivitas = 1.55

        elif aktivitas == 'sedang':
            faktor_aktivitas = 1.70

        elif aktivitas == 'berat':
            faktor_aktivitas = 2.00

    # TDEE
    tdee = round(bmr * faktor_aktivitas)

    # =================================
    # KEBUTUHAN GIZI MAKRO
    # =================================

    protein_kebutuhan = (0.15 * tdee) / 4

    lemak_kebutuhan = (0.20 * tdee) / 9

    karbohidrat_kebutuhan = (0.65 * tdee) / 4

      # =================================
    # CEK ADA KONSUMSI ATAU TIDAK
    # =================================

    ada_konsumsi = total_kalori > 0

    # =================================
    # RULE-BASED SYSTEM
    # EVALUASI GIZI HARIAN
    # =================================

    hasil_evaluasi = []

    rekomendasi_makanan = {
    'protein': [],
    'lemak': [],
    'karbohidrat': [],
    'kalori_kurang': [],
    'kalori_lebih': []
}

    status_kalori = 'belum_ada'
    status_protein = 'cukup'
    status_lemak = 'cukup'
    status_karbohidrat = 'cukup'

    if ada_konsumsi:
        # =================================
        # STATUS KALORI
        # =================================

        if total_kalori < bmr:

            status_kalori = 'dibawah_bmr'

            hasil_evaluasi.append(
                'Asupan kalori harian masih di bawah kebutuhan basal (BMR)'
            )

            cur = mysql.connection.cursor(DictCursor)

            cur.execute("""
                SELECT nama_makanan, deskripsi
                FROM rekomendasi_makanan
                WHERE kategori_gizi = 'kalori_kurang'
                ORDER BY RAND()
                LIMIT 3
            """)

            rekomendasi_makanan['kalori_kurang'] = [
                {
                    'nama': item['nama_makanan'],
                    'deskripsi': item['deskripsi']
                }
                for item in cur.fetchall()
            ]

            cur.close()

        elif total_kalori > tdee:

            status_kalori = 'surplus'

            hasil_evaluasi.append(
                'Asupan kalori harian melebihi kebutuhan harian (surplus)'
            )

            cur = mysql.connection.cursor(DictCursor)

            cur.execute("""
                SELECT nama_makanan, deskripsi
                FROM rekomendasi_makanan
                WHERE kategori_gizi = 'kalori_lebih'
                ORDER BY RAND()
                LIMIT 3
            """)

            rekomendasi_makanan['kalori_lebih'] = [
                {
                    'nama': item['nama_makanan'],
                    'deskripsi': item['deskripsi']
                }
                for item in cur.fetchall()
            ]

            cur.close()

        else:

            status_kalori = 'defisit'

            hasil_evaluasi.append(
                'Asupan kalori berada di bawah TDEE namun masih di atas BMR'
            )
            # =================================
            # STATUS PROTEIN
            # =================================

        if total_protein < protein_kebutuhan:

                status_protein = 'kurang'

                hasil_evaluasi.append(
                    'Protein harian masih kurang'
                )

                cur = mysql.connection.cursor(DictCursor)

                cur.execute("""
                    SELECT nama_makanan, deskripsi
                    FROM rekomendasi_makanan
                    WHERE kategori_gizi = 'protein_kurang'
                    ORDER BY RAND()
                    LIMIT 3
                """)

                rekomendasi_makanan['protein'] = [
                    {
                        'nama': item['nama_makanan'],
                        'deskripsi': item['deskripsi']
                    }
                    for item in cur.fetchall()
                ]

                cur.close()

            # =================================
            # STATUS LEMAK
            # =================================

        if total_lemak < lemak_kebutuhan:

                status_lemak = 'kurang'

                hasil_evaluasi.append(
                    'Lemak harian masih kurang'
                )

                cur = mysql.connection.cursor(DictCursor)

                cur.execute("""
                    SELECT nama_makanan, deskripsi
                    FROM rekomendasi_makanan
                    WHERE kategori_gizi = 'lemak_kurang'
                    ORDER BY RAND()
                    LIMIT 3
                """)

                rekomendasi_makanan['lemak'] = [
                    {
                        'nama': item['nama_makanan'],
                        'deskripsi': item['deskripsi']
                    }
                    for item in cur.fetchall()
                ]
                cur.close()

            # =================================
            # STATUS KARBOHIDRAT
            # =================================

        if total_karbohidrat < karbohidrat_kebutuhan:

                status_karbohidrat = 'kurang'

                hasil_evaluasi.append(
                    'Karbohidrat harian masih kurang'
                )

                cur = mysql.connection.cursor(DictCursor)

                cur.execute("""
                    SELECT nama_makanan, deskripsi
                    FROM rekomendasi_makanan
                    WHERE kategori_gizi = 'karbohidrat_kurang'
                    ORDER BY RAND()
                    LIMIT 3
                """)

                rekomendasi_makanan['karbohidrat'] = [
                    {
                        'nama': item['nama_makanan'],
                        'deskripsi': item['deskripsi']
                    }
                    for item in cur.fetchall()
                ]

                cur.close()

    # =================================
    # SIMPAN EVALUASI
    # HANYA JIKA ADA KONSUMSI
    # =================================

    if ada_konsumsi:

        cur = mysql.connection.cursor(DictCursor)

        cek_query = """
        SELECT * FROM evaluasi
        WHERE id_pengguna = %s
        AND tanggal = %s
        """

        cur.execute(cek_query, (
            session['user_id'],
            tanggal
        ))

        cek_data = cur.fetchone()

        # =========================
        # INSERT BARU
        # =========================
        if not cek_data:

            insert_query = """
            INSERT INTO evaluasi
            (
                id_pengguna,
                tanggal,
                status_kalori,
                status_protein,
                status_lemak,
                status_karbohidrat
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """

            cur.execute(insert_query, (
                session['user_id'],
                tanggal,
                status_kalori,
                status_protein,
                status_lemak,
                status_karbohidrat
            ))

        # =========================
        # UPDATE DATA YANG SUDAH ADA
        # =========================
        else:

            update_query = """
            UPDATE evaluasi
            SET
                status_kalori = %s,
                status_protein = %s,
                status_lemak = %s,
                status_karbohidrat = %s
            WHERE id_pengguna = %s
            AND tanggal = %s
            """

            cur.execute(update_query, (
                status_kalori,
                status_protein,
                status_lemak,
                status_karbohidrat,
                session['user_id'],
                tanggal
            ))

        mysql.connection.commit()

        cur.close()
        
    # =================================
    # RINGKASAN
    # =================================
    # =================================
    # RINGKASAN KALORI
    # =================================

    sisa_kalori = round(tdee - total_kalori)

    if tdee > 0:

        persen_kalori = round(
            (total_kalori / tdee) * 100
        )

    else:

        persen_kalori = 0

    if persen_kalori > 100:

        persen_kalori = 100

    # =================================
    # PIE CHART MAKRO
    # =================================

    kalori_protein = total_protein * 4

    kalori_lemak = total_lemak * 9

    kalori_karbohidrat = total_karbohidrat * 4

    total_kalori_makro = (
        kalori_protein +
        kalori_lemak +
        kalori_karbohidrat
    )

    if total_kalori_makro > 0:

        persen_pie_protein = round(
            (kalori_protein / total_kalori_makro) * 100,
            1
        )

        persen_pie_lemak = round(
            (kalori_lemak / total_kalori_makro) * 100,
            1
        )

        persen_pie_karbohidrat = round(
            (kalori_karbohidrat / total_kalori_makro) * 100,
            1
        )

    else:

        persen_pie_protein = 0
        persen_pie_lemak = 0
        persen_pie_karbohidrat = 0
        

    return render_template(
        'pemantauan_gizi.html',

        konsumsi=konsumsi,
        tanggal_terisi=tanggal_terisi,

        total_pagi=round(total_pagi),
        total_siang=round(total_siang),
        total_malam=round(total_malam),
        total_camilan=round(total_camilan),

        total_kalori=round(total_kalori),
        total_lemak=round(total_lemak, 1),
        total_protein=round(total_protein, 1),
        total_karbohidrat=round(total_karbohidrat, 1),

        tdee=tdee,
        bmr=round(bmr),

        status_kalori=status_kalori,

        sisa_kalori=sisa_kalori,
        persen_kalori=persen_kalori,
        persen_pie_protein=persen_pie_protein,
        persen_pie_lemak=persen_pie_lemak,
        persen_pie_karbohidrat=persen_pie_karbohidrat,

        tanggal=tanggal,
        tanggal_indonesia=tanggal_indonesia,
        hari_aktif=hari_aktif,
        minggu=minggu,
        label_hari=label_hari,
        protein_kebutuhan=protein_kebutuhan,
        lemak_kebutuhan=lemak_kebutuhan,
        karbohidrat_kebutuhan=karbohidrat_kebutuhan,
        hasil_evaluasi=hasil_evaluasi,
        rekomendasi_makanan=rekomendasi_makanan,
        ada_konsumsi=ada_konsumsi
    )

# TAMBAH KONSUMSI
@app.route('/tambah_konsumsi/<waktu_makan>')
def tambah_konsumsi(waktu_makan):

    if 'user_id' not in session:
        return redirect('/login')

    tanggal = request.args.get(
        'tanggal',
        datetime.now().strftime('%Y-%m-%d')
    )

    tanggal_obj = datetime.strptime(
        tanggal,
        '%Y-%m-%d'
    )

    bulan_indonesia = {
        1: 'Januari',
        2: 'Februari',
        3: 'Maret',
        4: 'April',
        5: 'Mei',
        6: 'Juni',
        7: 'Juli',
        8: 'Agustus',
        9: 'September',
        10: 'Oktober',
        11: 'November',
        12: 'Desember'
    }

    tanggal_indonesia = (
        f"{tanggal_obj.day} "
        f"{bulan_indonesia[tanggal_obj.month]} "
        f"{tanggal_obj.year}"
    )

    return render_template(
        'tambah_konsumsi.html',
        waktu_makan=waktu_makan,
        tanggal=tanggal,
        tanggal_indonesia=tanggal_indonesia
    )

@app.route('/predict', methods=['POST'])
def predict():
    if 'image' not in request.files:
        return jsonify({'error': 'Tidak ada gambar yang diunggah'}), 400

    file = request.files['image']
    if file.filename == '':
        return jsonify({'error': 'Tidak ada file yang dipilih'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': 'Format file tidak didukung'}), 400

    filepath = None
    try:
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        filename = secure_filename(file.filename)
        unique_filename = generate_unique_filename(filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        file.save(filepath)

        img_array = preprocess_image(filepath)
        predictions = model.predict(img_array)[0]

        top3_idx = predictions.argsort()[-3:][::-1]

        top3 = [
            {
                'label': idx_to_class.get(i, 'Tidak_Dikenali'),
                'confidence': float(predictions[i])
            }
            for i in top3_idx
        ]

        print("HASIL PREDIKSI:", top3)

        best = top3[0]
        best_conf = top3[0]['confidence']
        second_conf = top3[1]['confidence']

        confidence_gap = best_conf - second_conf
        if best_conf < 0.85 or confidence_gap < 0.20:
            return jsonify({
                'class': 'Tidak_Dikenali',
                'confidence': float(best_conf),
                'top3': top3
            })
        best_label = best['label']
        best_conf = best['confidence']
        if best_label in VARIANT_MAPPING:

            prefix = VARIANT_MAPPING[best_label]

            cur = mysql.connection.cursor(DictCursor)

            cur.execute("""
            SELECT
                id_makanan,
                nama_makanan,
                kalori,
                protein,
                lemak,
                karbohidrat
            FROM nutrisi_makanan
            WHERE nama_makanan LIKE %s
            ORDER BY nama_makanan
            """, ("%" + prefix + "%",))

            pilihan = cur.fetchall()

            cur.close()

            return jsonify({

                "class": best_label,

                "need_variant": True,

                "variants": pilihan,

                "image_url":
                f"/static/uploads/{unique_filename}"

            })
        nama_database = LABEL_MAPPING.get(
        best_label,
        best_label
)
        
        cur = mysql.connection.cursor(DictCursor)

        cur.execute("""
        SELECT
            id_makanan,
            nama_makanan,
            kalori,
            protein,
            lemak,
            karbohidrat
        FROM nutrisi_makanan
        WHERE nama_makanan = %s
        LIMIT 1
        """, (nama_database,))

        makanan = cur.fetchone()

        cur.close()

        # ==========================
        # MAKANAN DENGAN VARIAN
        # ==========================

        
        return jsonify({

            'class': best_label,

            'confidence': float(best_conf),

            'image_url':
            f"/static/uploads/{unique_filename}",

            'id_makanan':
            makanan['id_makanan'],

            'nama_makanan':
            makanan['nama_makanan'],

            'kalori':
            float(makanan['kalori']),

            'protein':
            float(makanan['protein']),

            'lemak':
            float(makanan['lemak']),

            'karbohidrat':
            float(makanan['karbohidrat'])
        })

    except Exception as e:
   	 import traceback

   	 print("ERROR PREDICT:")
   	 print(traceback.format_exc())

   	 return jsonify({
        	'error': str(e)
   	 }), 500

@app.route('/static/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


@app.route('/test-db')
def test_db():
    cur = mysql.connection.cursor(DictCursor)
    cur.execute("SELECT * FROM nutrisi_makanan")
    data = cur.fetchall()
    cur.close()
    return str(data)

# route register
@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'admin_id' in session:
        return redirect('/admin/dashboard')

    if 'user_id' in session:
        return redirect('/')

    if request.method == 'POST':

        username = request.form['username']
        password = request.form['password']
        confirm_password = request.form['confirm_password']

        cur = mysql.connection.cursor(DictCursor)

        # cek username sudah ada atau belum
        cur.execute(
            "SELECT * FROM pengguna WHERE username=%s",
            (username,)
        )

        existing_user = cur.fetchone()

        if existing_user:

            flash('Nama Pengguna Sudah Digunakan!', 'danger')

            cur.close()

            return redirect('/login')
        
        if password != confirm_password:
            
            flash('Konfirmasi Kata Sandi Tidak Cocok!', 'danger')
            
            return redirect('/register')
        
        session.clear()

        session['register_username'] = username
        session['register_password'] = password

        cur.close()

        return redirect('/lengkapi_profil')

    return render_template('register.html')

#route lengkapi_profil
@app.route('/lengkapi_profil', methods=['GET', 'POST'])
def lengkapi_profil():
    if 'admin_id' in session:
        return redirect('/admin/dashboard')

    if 'register_username' not in session:
        return redirect('/register')
    
    if request.method == 'POST':

        nama = request.form['nama']
        usia = int(request.form['usia'])
        print("USIA DARI FORM =", usia)
        jenis_kelamin = request.form['jenis_kelamin']
        berat_badan = request.form['berat_badan'].replace(',', '.')
        berat_badan = round(float(berat_badan), 2)
        tinggi_badan = int(request.form['tinggi_badan'])
        aktivitas = request.form['aktivitas']
        username = session['register_username']
        password = session['register_password']

        hashed_password = bcrypt.generate_password_hash(
            password
        ).decode('utf-8')

        cur = mysql.connection.cursor(DictCursor)

        query = """
        INSERT INTO pengguna
        (
            username,
            password,
            nama,
            usia,
            jenis_kelamin,
            berat_badan,
            tinggi_badan,
            aktivitas
        )
        VALUES
        (%s,%s,%s,%s,%s,%s,%s,%s)
        """

        cur.execute(query, (
            username,
            hashed_password,
            nama,
            usia,
            jenis_kelamin,
            berat_badan,
            tinggi_badan,
            aktivitas
        ))

        mysql.connection.commit()
        cur.close()

         # logout otomatis setelah register selesai
        session.clear()

        flash('Daftar Berhasil! Silakan Masuk.', 'success')

        return redirect('/login')
    
    return render_template('lengkapi_profil.html')

#route login 
@app.route('/login', methods=['GET', 'POST'])
def login():

    if 'admin_id' in session:
        return redirect('/admin/dashboard')

    if 'user_id' in session:
        return redirect('/')
    
    if request.method == 'POST':

        username = request.form['username']
        password = request.form['password']

        cur = mysql.connection.cursor(DictCursor)

        cur.execute(
            "SELECT * FROM pengguna WHERE username=%s",
            (username,)
        )

        user = cur.fetchone()

        cur.close()

        if user:

            stored_password = user['password']

            if bcrypt.check_password_hash(stored_password, password):
                
                session.clear()

                session.permanent = True
                
                session['user_id'] = user['id_pengguna']
                session['username'] = user['username']

                return redirect('/')

        flash('Nama Pengguna atau Kata Sandi salah!', 'danger')

        return redirect('/login')

    return render_template('login.html')

# route edit profile
@app.route('/edit_profile', methods=['GET', 'POST'])
def edit_profile():

    if 'admin_id' in session:
        return redirect('/admin/dashboard')

    if 'user_id' not in session:
        return redirect('/login')

    user_id = session.get('user_id')

    cur = mysql.connection.cursor(DictCursor)

    if request.method == 'POST':

        nama = request.form['nama']
        usia = int(request.form['usia'])
        print("USIA DARI FORM =", usia)
        jenis_kelamin = request.form['jenis_kelamin']
        berat_badan = request.form['berat_badan'].replace(',', '.')
        berat_badan = round(float(berat_badan), 2)
        tinggi_badan = int(request.form['tinggi_badan'])
        aktivitas = request.form['aktivitas']

        query = """
        UPDATE pengguna
        SET
            nama=%s,
            usia=%s,
            jenis_kelamin=%s,
            berat_badan=%s,
            tinggi_badan=%s,
            aktivitas=%s
        WHERE id_pengguna=%s
        """

        cur.execute(query, (
            nama,
            usia,
            jenis_kelamin,
            berat_badan,
            tinggi_badan,
            aktivitas,
            user_id
        ))

        mysql.connection.commit()

        flash('Profil Berhasil Diperbarui!', 'success')

        return redirect('/profile')

    query = """
        SELECT
            id_pengguna,
            username,
            password,
            nama,
            usia,
            jenis_kelamin,
            berat_badan,
            tinggi_badan,
            aktivitas
        FROM pengguna
        WHERE id_pengguna=%s
        """ 

    cur.execute(query, (user_id,))

    user = cur.fetchone()

    if not user:

        session.clear()

        return redirect('/login')

    cur.close()

    return render_template(
    'edit_profile.html',
    user=user
    )

#route logout
@app.route('/logout')
def logout():

    session.clear()

    return redirect('/')

#route profil
@app.route('/profile')
def profile():

    if 'admin_id' in session:
        return redirect('/admin/dashboard')

    if 'user_id' not in session:
        return redirect('/login')

    cur = mysql.connection.cursor(DictCursor)

    query = """
    SELECT
        id_pengguna,
        username,
        password,
        nama,
        usia,
        jenis_kelamin,
        berat_badan,
        tinggi_badan,
        aktivitas
    FROM pengguna
    WHERE id_pengguna = %s
    """

    cur.execute(query, (session['user_id'],))

    user = cur.fetchone()

    cur.close()

    # =========================
    # HITUNG BMR
    # =========================

    usia = int(user['usia'])
    jenis_kelamin = user['jenis_kelamin']
    berat_badan = float(user['berat_badan'])
    tinggi_badan = int(user['tinggi_badan'])
    aktivitas = user['aktivitas']

    # =========================
    # HITUNG BMR
    # =========================

    if jenis_kelamin == 'Laki-laki':

        bmr = (
            65 +
            (13.7 * berat_badan) +
            (5 * tinggi_badan) -
            (6.8 * usia)
        )

    else:

        bmr = (
            655 +
            (9.6 * berat_badan) +
            (1.8 * tinggi_badan) -
            (4.7 * usia)
        )

    # =========================
    # HITUNG TDEE
    # =========================

    if jenis_kelamin == 'Laki-laki':

        if aktivitas == 'sangat_ringan':
            faktor_aktivitas = 1.30

        elif aktivitas == 'ringan':
            faktor_aktivitas = 1.65

        elif aktivitas == 'sedang':
            faktor_aktivitas = 1.76

        else:
            faktor_aktivitas = 2.10

    else:

        if aktivitas == 'sangat_ringan':
            faktor_aktivitas = 1.30

        elif aktivitas == 'ringan':
            faktor_aktivitas = 1.55

        elif aktivitas == 'sedang':
            faktor_aktivitas = 1.70

        else:
            faktor_aktivitas = 2.00

    # =========================
    # HITUNG TDEE AKHIR
    # =========================

    tdee = round(bmr * faktor_aktivitas, 2)
    
    # =========================
    # STATUS BMI WHO
    # =========================

    # =========================
# STATUS IMT ASIA PASIFIK
# =========================

    if tinggi_badan <= 0 or berat_badan <= 0:

        bmi = 0
        status_bmi = '-'
        warna_bmi = 'text-gray-500'
        posisi_bmi = '0%'

        bb_min_ideal = 0
        bb_max_ideal = 0

    else:

        tinggi_meter = tinggi_badan / 100

        bmi = round(
            berat_badan / (tinggi_meter ** 2),
            1
        )

        bb_min_ideal = round(
            18.5 * (tinggi_meter ** 2),
            1
        )

        bb_max_ideal = round(
            22.9 * (tinggi_meter ** 2),
            1
        )

        if bmi < 18.5:

            status_bmi = 'Berat Badan Kurang'
            warna_bmi = 'text-blue-500'
            posisi_bmi = '12%'

        elif bmi <= 22.9:

            status_bmi = 'Normal'
            warna_bmi = 'text-green-500'
            posisi_bmi = '38%'

        elif bmi <= 24.9:

            status_bmi = 'Berat Badan Lebih'
            warna_bmi = 'text-yellow-500'
            posisi_bmi = '62%'

        else:

            status_bmi = 'Obesitas'
            warna_bmi = 'text-red-500'
            posisi_bmi = '88%'

    return render_template(
        'profile.html',
        user=user,
        bmr=round(bmr, 2),
        tdee=round(tdee, 2),

        bmi=bmi,
        status_bmi=status_bmi,
        warna_bmi=warna_bmi,
        posisi_bmi=posisi_bmi,

        bb_min_ideal=bb_min_ideal,
        bb_max_ideal=bb_max_ideal
    )

# =========================================
# SEARCH MAKANAN REALTIME + PAGINATION
# =========================================
@app.route('/search_makanan')
def search_makanan():

    keyword = request.args.get('keyword', '')
    page = request.args.get('page', 1, type=int)

    limit = 10
    offset = (page - 1) * limit

    cur = mysql.connection.cursor(DictCursor)

    # =====================================
    # TOTAL DATA TANPA DUPLIKAT
    # =====================================
    count_query = """
    SELECT COUNT(*) FROM (
        SELECT nama_makanan
        FROM nutrisi_makanan
        WHERE nama_makanan LIKE %s
        GROUP BY nama_makanan
    ) AS hasil_unik
    """

    cur.execute(
        count_query,
        ('%' + keyword + '%',)
    )

    hasil_count = cur.fetchone()
    total_data = list(hasil_count.values())[0]

    # =====================================
    # DATA MAKANAN TANPA DUPLIKAT
    # =====================================
    query = """
SELECT
    MIN(id_makanan) as id_makanan,
    nama_makanan,
    MIN(kalori) as kalori,
    MIN(protein) as protein,
    MIN(lemak) as lemak,
    MIN(karbohidrat) as karbohidrat
FROM nutrisi_makanan
WHERE nama_makanan LIKE %s
GROUP BY nama_makanan
ORDER BY nama_makanan ASC
LIMIT %s OFFSET %s
"""
    cur.execute(
        query,
        (
            '%' + keyword + '%',
            limit,
            offset
        )
    )

    data = cur.fetchall()

    cur.close()

    hasil = []

    for item in data:

        hasil.append({
        'id_makanan': item['id_makanan'],
        'nama_makanan': item['nama_makanan'],

        'kalori': float(item['kalori'] or 0),
        'protein': float(item['protein'] or 0),
        'lemak': float(item['lemak'] or 0),
        'karbohidrat': float(item['karbohidrat'] or 0)
        })

    return jsonify({
    'data': hasil,
    'page': page,
    'limit': limit,
    'total_data': total_data
})


 # =========================================
# TAMBAH KONSUMSI KE DATABASE
# =========================================
@app.route('/tambah_konsumsi_db', methods=['POST'])
def tambah_konsumsi_db():

    if 'user_id' not in session:
        return jsonify({'success': False})

    data = request.get_json()

    id_makanan = data.get('id_makanan')
    waktu_makan = data.get('waktu_makan')

    mapping = {
        'makan_pagi': 'pagi',
        'makan_siang': 'siang',
        'makan_malam': 'malam',
        'camilan': 'camilan'
    }

    waktu_db = mapping.get(waktu_makan, 'pagi')

    cur = mysql.connection.cursor(DictCursor)

    query = """
    INSERT INTO konsumsi
    (
        id_pengguna,
        id_makanan,
        waktu_makan,
        jumlah,
        tanggal
    )
    VALUES (%s, %s, %s, %s, %s)
    """
    jumlah = data.get('jumlah', 100)
    tanggal = data.get('tanggal')

    cur.execute(query, (
    session['user_id'],
    id_makanan,
    waktu_db,
    jumlah,
    tanggal
))

    mysql.connection.commit()
    cur.close()

    return jsonify({
        'success': True
    })

# =========================================
# EDIT KONSUMSI
# =========================================
@app.route('/edit_konsumsi', methods=['POST'])
def edit_konsumsi():

    if 'user_id' not in session:
        return jsonify({
            'success': False
        })

    data = request.get_json()

    id_konsumsi = data['id_konsumsi']
    jumlah = data['jumlah']

    cur = mysql.connection.cursor(DictCursor)

    query = """
    UPDATE konsumsi
    SET jumlah = %s
    WHERE id_konsumsi = %s
    AND id_pengguna = %s
    """

    cur.execute(query, (
        jumlah,
        id_konsumsi,
        session['user_id']
    ))

    mysql.connection.commit()
    cur.close()

    return jsonify({
        'success': True
    })

# =========================================
# HAPUS KONSUMSI
# =========================================
@app.route('/hapus_konsumsi', methods=['POST'])
def hapus_konsumsi():

    if 'user_id' not in session:
        return jsonify({
            'success': False
        })

    data = request.get_json()

    id_konsumsi = data['id_konsumsi']

    cur = mysql.connection.cursor(DictCursor)

    # =========================================
    # AMBIL DATA KONSUMSI DULU
    # =========================================
    cur.execute("""
        SELECT
            id_pengguna,
            tanggal
        FROM konsumsi
        WHERE id_konsumsi = %s
        AND id_pengguna = %s
    """, (
        id_konsumsi,
        session['user_id']
    ))

    konsumsi = cur.fetchone()

    # JIKA DATA TIDAK ADA
    if not konsumsi:

        cur.close()

        return jsonify({
            'success': False
        })

    id_pengguna = konsumsi['id_pengguna']
    tanggal = konsumsi['tanggal']

    # =========================================
    # HAPUS KONSUMSI
    # =========================================
    query = """
    DELETE FROM konsumsi
    WHERE id_konsumsi = %s
    AND id_pengguna = %s
    """

    cur.execute(query, (
        id_konsumsi,
        session['user_id']
    ))
    
    # =========================================
    # CEK APAKAH MASIH ADA KONSUMSI
    # DI TANGGAL TERSEBUT
    # =========================================
    cur.execute("""
        SELECT COUNT(*) as total
        FROM konsumsi
        WHERE id_pengguna = %s
        AND tanggal = %s
    """, (
        id_pengguna,
        tanggal
    ))

    sisa = cur.fetchone()['total']

    # =========================================
    # JIKA SUDAH TIDAK ADA KONSUMSI
    # HAPUS EVALUASI
    # =========================================
    if sisa == 0:

        cur.execute("""
            DELETE FROM evaluasi
            WHERE id_pengguna = %s
            AND tanggal = %s
        """, (
            id_pengguna,
            tanggal
        ))

    mysql.connection.commit()

    cur.close()

    return jsonify({
        'success': True
    })


# =========================================
# LOGIN ADMIN
# =========================================
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():

    if 'user_id' in session:
        return redirect('/')

    if 'admin_id' in session:
        return redirect('/admin/dashboard')

    if request.method == 'POST':

        username = request.form['username']
        password = request.form['password']

        cur = mysql.connection.cursor(DictCursor)

        cur.execute(
            "SELECT * FROM admin WHERE username=%s",
            (username,)
        )

        admin = cur.fetchone()

        cur.close()

        if admin:

            stored_password = admin['password_hash']

            if bcrypt.check_password_hash(stored_password, password):
               
                session.clear()

                session.permanent = True
                
                session['admin_id'] = admin['id_admin']
                session['admin_username'] = admin['username']

                return redirect('/admin/dashboard')

        flash('Username atau Password Admin Salah!', 'danger')

        return redirect('/admin/login')

    return render_template('admin/login.html')

# =========================================
# DASHBOARD ADMIN
# =========================================
@app.route('/admin/dashboard')
def admin_dashboard():

    if 'admin_id' not in session:
        return redirect('/admin/login')

    cur = mysql.connection.cursor(DictCursor)

    # TOTAL USER
    cur.execute("SELECT COUNT(*) FROM pengguna")
    total_pengguna = list(cur.fetchone().values())[0]

    # TOTAL MAKANAN
    cur.execute("SELECT COUNT(*) FROM nutrisi_makanan")
    total_makanan = list(cur.fetchone().values())[0]

    # TOTAL REKOMENDASI
    cur.execute("SELECT COUNT(*) FROM rekomendasi_makanan")
    total_rekomendasi = list(cur.fetchone().values())[0]

    # TOTAL MONITORING GIZI
    cur.execute("SELECT COUNT(*) FROM evaluasi")
    total_monitoring = list(cur.fetchone().values())[0]

    # =========================================
    # GRAFIK STATUS KALORI
    # =========================================

    cur.execute("""
    SELECT
        status_kalori,
        COUNT(*) as total
    FROM evaluasi
    GROUP BY status_kalori
    """)

    status_kalori = cur.fetchall()
    # =========================================
    # HITUNG PERSENTASE STATUS KALORI
    # =========================================

    total_evaluasi = sum(
        item['total']
        for item in status_kalori
    )

    jumlah_bmr = 0
    jumlah_defisit = 0
    jumlah_surplus = 0

    for item in status_kalori:

        if item['status_kalori'] == 'dibawah_bmr':
            jumlah_bmr = item['total']

        elif item['status_kalori'] == 'defisit':
            jumlah_defisit = item['total']

        elif item['status_kalori'] == 'surplus':
            jumlah_surplus = item['total']

    if total_evaluasi > 0:

        persen_bmr = round(
            (jumlah_bmr / total_evaluasi) * 100,
            1
        )

        persen_defisit = round(
            (jumlah_defisit / total_evaluasi) * 100,
            1
        )

        persen_surplus = round(
            (jumlah_surplus / total_evaluasi) * 100,
            1
        )

    else:

        persen_bmr = 0
        persen_defisit = 0
        persen_surplus = 0

    # =========================================
    # STATUS BMI / IMT PENGGUNA
    # =========================================

    cur.execute("""
    SELECT
        berat_badan,
        tinggi_badan
    FROM pengguna
    WHERE berat_badan IS NOT NULL
    AND tinggi_badan IS NOT NULL
    """)

    data_bmi = cur.fetchall()

    berat_badan_kurang = 0
    normal = 0
    berat_badan_lebih = 0
    obesitas = 0

    for item in data_bmi:

        berat = float(item['berat_badan'])
        tinggi = float(item['tinggi_badan']) / 100

        bmi = berat / (tinggi ** 2)

        if bmi < 18.5:
            berat_badan_kurang += 1

        elif bmi <= 22.9:
            normal += 1

        elif bmi <= 24.9:
            berat_badan_lebih += 1

        else:
            obesitas += 1
        
    cur.close()

    return render_template(
        'admin/dashboard.html',

        total_pengguna=total_pengguna,
        total_makanan=total_makanan,
        total_rekomendasi=total_rekomendasi,
        total_monitoring=total_monitoring,
        persen_bmr=persen_bmr,
        persen_defisit=persen_defisit,
        persen_surplus=persen_surplus,
        status_kalori=status_kalori,
        berat_badan_kurang=berat_badan_kurang,
        normal=normal,
        berat_badan_lebih=berat_badan_lebih,
        obesitas=obesitas
    )

# =========================================
# LOGOUT ADMIN
# =========================================
@app.route('/admin/logout')
def admin_logout():

    session.clear()

    return redirect('/admin/login')

# =========================================
# DATA NUTRISI MAKANAN
# =========================================
@app.route('/admin/makanan')
def admin_makanan():

    if 'admin_id' not in session:
        return redirect('/admin/login')

    # =========================================
    # PAGINATION
    # =========================================
    page = request.args.get('page', 1, type=int)

    show = request.args.get('show', 10, type=int)

    search = request.args.get('search', '')

    offset = (page - 1) * show

    cur = mysql.connection.cursor(DictCursor)

    # =========================================
    # TOTAL DATA
    # =========================================
    count_query = """
    SELECT COUNT(*) as total
    FROM nutrisi_makanan
    WHERE nama_makanan LIKE %s
    """

    cur.execute(
        count_query,
        ('%' + search + '%',)
    )

    total_data = cur.fetchone()['total']

    total_page = (
        total_data + show - 1
    ) // show

    # =========================================
    # AMBIL DATA MAKANAN
    # =========================================
    query = """
    SELECT *
    FROM nutrisi_makanan
    WHERE nama_makanan LIKE %s
    ORDER BY id_makanan DESC
    LIMIT %s OFFSET %s
    """

    cur.execute(query, (
        '%' + search + '%',
        show,
        offset
    ))

    makanan = cur.fetchall()

    cur.close()

    return render_template(

        'admin/makanan.html',

        makanan=makanan,

        page=page,

        show=show,

        total_page=total_page,

        total_data=total_data,

        search=search
    )

# =========================================
# HAPUS MAKANAN
# =========================================
@app.route('/admin/hapus_makanan', methods=['POST'])
def hapus_makanan():

    if 'admin_id' not in session:

        return jsonify({
            'success': False
        })

    data = request.get_json()

    id_makanan = data['id_makanan']

    cur = mysql.connection.cursor(DictCursor)

    query = """
    DELETE FROM nutrisi_makanan
    WHERE id_makanan = %s
    """

    cur.execute(query, (id_makanan,))

    mysql.connection.commit()

    cur.close()

    return jsonify({
        'success': True
    })

# =========================================
# AJAX DATA MAKANAN
# =========================================
@app.route('/admin/get_makanan')
def get_makanan():

    if 'admin_id' not in session:
        return jsonify([])

    page = request.args.get('page', 1, type=int)

    show = request.args.get('show', 10, type=int)

    search = request.args.get('search', '')

    offset = (page - 1) * show

    cur = mysql.connection.cursor(DictCursor)

    # TOTAL DATA
    count_query = """
    SELECT COUNT(*) as total
    FROM nutrisi_makanan
    WHERE nama_makanan LIKE %s
    """

    cur.execute(
        count_query,
        ('%' + search + '%',)
    )

    total_data = cur.fetchone()['total']

    total_page = (
        total_data + show - 1
    ) // show

    # DATA
    query = """
    SELECT *
    FROM nutrisi_makanan
    WHERE nama_makanan LIKE %s
    ORDER BY id_makanan DESC
    LIMIT %s OFFSET %s
    """

    cur.execute(query, (
        '%' + search + '%',
        show,
        offset
    ))

    data = cur.fetchall()

    cur.close()

    return jsonify({

        'data': data,

        'page': page,

        'show': show,

        'total_page': total_page,

        'total_data': total_data
    })
# =========================================
# EDIT MAKANAN
# =========================================
@app.route('/admin/edit_makanan', methods=['POST'])
def edit_makanan():
    if 'admin_id' not in session:
        return jsonify({
            'success': False,
            'message': 'Unauthorized'
        })
    data = request.get_json()

    nama_makanan = data.get('nama_makanan', '').strip()

    kalori = str(data.get('kalori', '')).strip()
    protein = str(data.get('protein', '')).strip()
    lemak = str(data.get('lemak', '')).strip()
    karbohidrat = str(data.get('karbohidrat', '')).strip()

    # =========================
    # VALIDASI KOSONG
    # =========================
    if (
        not nama_makanan or
        not kalori or
        not protein or
        not lemak or
        not karbohidrat
    ):
        return jsonify({
            'success': False,
            'message': 'Semua data wajib diisi'
        })

    # =========================
    # VALIDASI ANGKA
    # =========================
    try:

        kalori = float(kalori)
        protein = float(protein)
        lemak = float(lemak)
        karbohidrat = float(karbohidrat)

    except ValueError:

        return jsonify({
            'success': False,
            'message': 'Kalori, protein, lemak, dan karbohidrat harus berupa angka'
        })

    # =========================
    # VALIDASI NEGATIF
    # =========================
    if (
        kalori < 0 or
        protein < 0 or
        lemak < 0 or
        karbohidrat < 0
    ):
        return jsonify({
            'success': False,
            'message': 'Nilai gizi tidak boleh negatif'
        })

    cur = mysql.connection.cursor(DictCursor)

    query = """
    UPDATE nutrisi_makanan
    SET
        nama_makanan = %s,
        kalori = %s,
        protein = %s,
        lemak = %s,
        karbohidrat = %s
    WHERE id_makanan = %s
    """

    cur.execute(

        query,

        (
            nama_makanan,
            kalori,
            protein,
            lemak,
            karbohidrat,
            data['id_makanan']
        )

    )

    mysql.connection.commit()

    cur.close()

    return jsonify({
        'success': True
    })
# =========================================
# TAMBAH MAKANAN
# =========================================
@app.route('/admin/tambah_makanan', methods=['POST'])
def tambah_makanan():
    if 'admin_id' not in session:
        return jsonify({
            'success': False,
            'message': 'Unauthorized'
        })

    data = request.get_json()

    nama_makanan = data.get('nama_makanan', '').strip()

    kalori = str(data.get('kalori', '')).strip()
    protein = str(data.get('protein', '')).strip()
    lemak = str(data.get('lemak', '')).strip()
    karbohidrat = str(data.get('karbohidrat', '')).strip()

    # =========================
    # VALIDASI KOSONG
    # =========================
    if (
        not nama_makanan or
        not kalori or
        not protein or
        not lemak or
        not karbohidrat
    ):
        return jsonify({
            'success': False,
            'message': 'Semua data wajib diisi'
        })

    # =========================
    # VALIDASI ANGKA
    # =========================
    try:

        kalori = float(kalori)
        protein = float(protein)
        lemak = float(lemak)
        karbohidrat = float(karbohidrat)

    except ValueError:

        return jsonify({
            'success': False,
            'message': 'Kalori, protein, lemak, dan karbohidrat harus berupa angka'
        })

    # =========================
    # VALIDASI NEGATIF
    # =========================
    if (
        kalori < 0 or
        protein < 0 or
        lemak < 0 or
        karbohidrat < 0
    ):
        return jsonify({
            'success': False,
            'message': 'Nilai gizi tidak boleh negatif'
        })

    cur = mysql.connection.cursor(DictCursor)

    query = """
    INSERT INTO nutrisi_makanan
    (
        nama_makanan,
        kalori,
        protein,
        lemak,
        karbohidrat
    )
    VALUES (%s, %s, %s, %s, %s)
    """

    cur.execute(query, (
        nama_makanan,
        kalori,
        protein,
        lemak,
        karbohidrat
    ))

    mysql.connection.commit()

    cur.close()

    return jsonify({
        'success': True
    })
# =========================================
# DATA REKOMENDASI
# =========================================
@app.route('/admin/rekomendasi')
def admin_rekomendasi():

    if 'admin_id' not in session:
        return redirect('/admin/login')

    return render_template(
        'admin/rekomendasi.html'
    )
# AJAX DATA REKOMENDASI
# =========================================
@app.route('/admin/get_rekomendasi')
def get_rekomendasi():

    if 'admin_id' not in session:
        return jsonify([])

    page = request.args.get('page', 1, type=int)
    show = request.args.get('show', 10, type=int)
    search = request.args.get('search', '')

    offset = (page - 1) * show

    cur = mysql.connection.cursor(DictCursor)

    cur.execute("""
        SELECT COUNT(*) as total
        FROM rekomendasi_makanan
        WHERE nama_makanan LIKE %s
    """, ('%' + search + '%',))

    total_data = cur.fetchone()['total']

    total_page = (total_data + show - 1) // show

    cur.execute("""
        SELECT *
        FROM rekomendasi_makanan
        WHERE nama_makanan LIKE %s
        ORDER BY id_rekomendasi DESC
        LIMIT %s OFFSET %s
    """, (
        '%' + search + '%',
        show,
        offset
    ))

    data = cur.fetchall()

    cur.close()

    return jsonify({
        'data': data,
        'page': page,
        'show': show,
        'total_page': total_page,
        'total_data': total_data
    })
# =========================================
# TAMBAH REKOMENDASI
# =========================================
@app.route('/admin/tambah_rekomendasi', methods=['POST'])
def tambah_rekomendasi():
    if 'admin_id' not in session:
        return jsonify({
            'success': False,
            'message': 'Unauthorized'
        })
    data = request.get_json()

    nama_makanan = data.get('nama_makanan', '').strip()
    deskripsi = data.get('deskripsi', '').strip()
    kategori_gizi = data.get('kategori_gizi', '').strip()

    if not nama_makanan or not deskripsi or not kategori_gizi:

        return jsonify({
            'success': False,
            'message': 'Semua data wajib diisi'
        })

    cur = mysql.connection.cursor(DictCursor)

    cur.execute("""
        INSERT INTO rekomendasi_makanan
        (
            nama_makanan,
            deskripsi,
            kategori_gizi
        )
        VALUES (%s,%s,%s)
    """, (
        nama_makanan,
        deskripsi,
        kategori_gizi
    ))

    mysql.connection.commit()

    cur.close()

    return jsonify({
        'success': True
    })
# =========================================
# EDIT REKOMENDASI
# =========================================
@app.route('/admin/edit_rekomendasi', methods=['POST'])
def edit_rekomendasi():
    if 'admin_id' not in session:
        return jsonify({
            'success': False,
            'message': 'Unauthorized'
        })
    data = request.get_json()

    nama_makanan = data.get('nama_makanan', '').strip()
    deskripsi = data.get('deskripsi', '').strip()
    kategori_gizi = data.get('kategori_gizi', '').strip()

    if not nama_makanan or not deskripsi or not kategori_gizi:

        return jsonify({
            'success': False,
            'message': 'Semua data wajib diisi'
        })

    cur = mysql.connection.cursor(DictCursor)

    cur.execute("""
        UPDATE rekomendasi_makanan
        SET
            nama_makanan=%s,
            deskripsi=%s,
            kategori_gizi=%s
        WHERE id_rekomendasi=%s
    """, (
        nama_makanan,
        deskripsi,
        kategori_gizi,
        data['id_rekomendasi']
    ))

    mysql.connection.commit()

    cur.close()

    return jsonify({
        'success': True
    })
# =========================================
# HAPUS REKOMENDASI
# =========================================
@app.route('/admin/hapus_rekomendasi', methods=['POST'])
def hapus_rekomendasi():

    if 'admin_id' not in session:
        return jsonify({
            'success': False
        })

    data = request.get_json()

    id_rekomendasi = data['id_rekomendasi']

    cur = mysql.connection.cursor(DictCursor)

    cur.execute("""
        DELETE FROM rekomendasi_makanan
        WHERE id_rekomendasi = %s
    """, (id_rekomendasi,))

    mysql.connection.commit()

    cur.close()

    return jsonify({
        'success': True
    })
# =========================================
# DATA PENGGUNA
# =========================================
@app.route('/admin/pengguna')
def admin_pengguna():

    if 'admin_id' not in session:
        return redirect('/admin/login')

    page = request.args.get('page', 1, type=int)
    show = request.args.get('show', 10, type=int)
    search = request.args.get('search', '')

    offset = (page - 1) * show

    cur = mysql.connection.cursor(DictCursor)

    # Total data
    cur.execute("""
        SELECT COUNT(*) as total
        FROM pengguna
        WHERE
            username LIKE %s
            OR nama LIKE %s
    """, (
        '%' + search + '%',
        '%' + search + '%'
    ))

    total_data = cur.fetchone()['total']

    total_page = (total_data + show - 1) // show

    # Data pengguna
    cur.execute("""
        SELECT *
        FROM pengguna
        WHERE
            username LIKE %s
            OR nama LIKE %s
        ORDER BY id_pengguna DESC
        LIMIT %s OFFSET %s
    """, (
        '%' + search + '%',
        '%' + search + '%',
        show,
        offset
    ))

    pengguna = cur.fetchall()

    cur.close()

    return render_template(
        'admin/pengguna.html',

        pengguna=pengguna,

        page=page,
        show=show,

        total_page=total_page,
        total_data=total_data,

        search=search
    )
# =========================================
# AJAX DATA PENGGUNA
# =========================================
@app.route('/admin/get_pengguna')
def get_pengguna():

    if 'admin_id' not in session:
        return jsonify([])

    page = request.args.get('page', 1, type=int)
    show = request.args.get('show', 10, type=int)
    search = request.args.get('search', '')

    offset = (page - 1) * show

    cur = mysql.connection.cursor(DictCursor)

    cur.execute("""
        SELECT COUNT(*) as total
        FROM pengguna
        WHERE
            username LIKE %s
            OR nama LIKE %s
    """,(
        '%' + search + '%',
        '%' + search + '%'
    ))

    total_data = cur.fetchone()['total']

    total_page = (total_data + show - 1) // show

    cur.execute("""
        SELECT
            id_pengguna,
            username,
            nama,
            usia,
            jenis_kelamin
        FROM pengguna
        WHERE
            username LIKE %s
            OR nama LIKE %s
        ORDER BY id_pengguna DESC
        LIMIT %s OFFSET %s
    """,(
        '%' + search + '%',
        '%' + search + '%',
        show,
        offset
    ))

    data = cur.fetchall()

    cur.close()

    return jsonify({

        'data':data,

        'page':page,

        'show':show,

        'total_page':total_page,

        'total_data':total_data

    })
if __name__ == '__main__':
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    app.run(host='0.0.0.0', port=5000, debug=True)
