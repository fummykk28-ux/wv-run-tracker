import os
from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.utils import secure_filename
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

# --- 設定 ---
app = Flask(__name__)
# ⚠️ 本番環境ではもっと複雑なキーに設定してください
app.config['SECRET_KEY'] = 'your_super_secret_key_change_me' 
app.config['UPLOAD_FOLDER'] = 'uploads'
# 環境変数からデータベースURLを取得。Renderで設定します。
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('postgresql://wandervogel_run_tracker_user:z2taktTupa8XZfKIVPBmbT8qXSVZyZDi@dpg-d3q8jdodl3ps73bo2gkg-a/wandervogel_run_tracker')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# 許可する拡張子（画像ファイル）
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

# 管理者情報（仮）
ADMIN_ID = "server_admin"
ADMIN_PASSWORD = "very_secure_password" # ⚠️ 実際はハッシュ化すべき

# アップロードフォルダが存在しない場合は作成
if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

# --- データベース設定 ---
db = SQLAlchemy(app)

class User(UserMixin, db.Model):
    """部員（ユーザー）モデル"""
    id = db.Column(db.Integer, primary_key=True)
    # 部員番号として使用
    username = db.Column(db.String(80), unique=True, nullable=False)
    # 実際はハッシュ化して保存すべき
    password = db.Column(db.String(200), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)

    def __init__(self, username, password, is_admin=False):
        self.username = username
        self.password = password
        self.is_admin = is_admin

class RunRecord(db.Model):
    """ランニング記録モデル"""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    # サーバーに保存されたファイル名
    filename = db.Column(db.String(200), nullable=False)
    upload_date = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('records', lazy=True))

# --- ログインマネージャーの設定 ---
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# --- 初期ユーザー（部員、管理者）の作成 ---
# ★このブロックがデータベースの作成と初期ユーザーの登録を行います。
# データベースの初期化と初期ユーザーの作成を関数化
def initialize_database():
    with app.app_context():
        # データベーステーブルが存在しない場合に作成
        db.create_all()

        # 初期ユーザーの作成は、テーブル作成後に行う
        # 部員番号1〜5のユーザーを作成（テスト用）
        for i in range(1, 6):
            if not User.query.filter_by(username=str(i)).first():
                db.session.add(User(username=str(i), password=str(i)))

        # 管理者アカウントの作成
        if not User.query.filter_by(username=ADMIN_ID).first():
            db.session.add(User(username=ADMIN_ID, password=ADMIN_PASSWORD, is_admin=True))

        db.session.commit()

# サーバー起動後、最初の処理としてデータベースを初期化します
initialize_database()

# --- ユーティリティ関数 ---
def allowed_file(filename):
    """許可された拡張子かチェック"""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# --- ルーティング ---

@app.route('/')
def index():
    """ホーム画面"""
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """ログイン処理"""
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        # パスワードは比較せず、ここでは簡易的に一致チェック（実際はハッシュ化されたパスワードを比較）
        if user and user.password == password:
            login_user(user)
            flash('ログインに成功しました。', 'success')
            return redirect(url_for('upload_file'))
        else:
            flash('部員番号またはパスワードが間違っています。', 'danger')

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    """ログアウト処理"""
    logout_user()
    flash('ログアウトしました。', 'info')
    return redirect(url_for('index'))

@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload_file():
    """ファイルアップロード処理"""
    # 管理者はアップロード不可
    if current_user.is_admin:
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        # ファイルがリクエストに含まれているか確認
        if 'file' not in request.files:
            flash('ファイルが選択されていません。', 'danger')
            return redirect(request.url)
        
        file = request.files['file']
        
        # ファイル名がない場合
        if file.filename == '':
            flash('ファイルが選択されていません。', 'danger')
            return redirect(request.url)
        
        if file and allowed_file(file.filename):
            # ファイル名の安全化
            original_filename = secure_filename(file.filename)
            # 保存するファイル名：ユーザーID-タイムスタンプ-元のファイル名.拡張子
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            file_extension = original_filename.rsplit('.', 1)[1].lower()
            
            # 部員番号をファイル名に含めて一意性を確保
            unique_filename = f"{current_user.username}-{timestamp}.{file_extension}"

            # ファイルを保存
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
            file.save(file_path)

            # データベースに記録を保存
            new_record = RunRecord(user_id=current_user.id, filename=unique_filename)
            db.session.add(new_record)
            db.session.commit()

            flash('ランニング記録のアップロードが完了しました！', 'success')
            return redirect(url_for('upload_file'))
        else:
            flash('許可されていないファイル形式です。画像ファイル（PNG, JPG, JPEG, GIF）を選択してください。', 'danger')

    # ユーザーの過去のアップロード記録を表示（最新5件）
    user_records = RunRecord.query.filter_by(user_id=current_user.id).order_by(RunRecord.upload_date.desc()).limit(5).all()

    return render_template('upload.html', user_records=user_records)

@app.route('/admin')
@login_required
def admin_dashboard():
    """管理者（サーバー主）ダッシュボード"""
    # 管理者権限のチェック
    if not current_user.is_admin:
        flash('管理者権限がありません。', 'danger')
        return redirect(url_for('index'))

    # 全てのランニング記録を取得（ユーザー情報と共に）
    all_records = RunRecord.query.join(User).order_by(RunRecord.upload_date.desc()).all()
    
    # ユーザーごとの最新アップロード日時を取得
    user_latest_uploads = {}
    users = User.query.filter_by(is_admin=False).all()
    for user in users:
        latest_record = RunRecord.query.filter_by(user_id=user.id).order_by(RunRecord.upload_date.desc()).first()
        user_latest_uploads[user.username] = latest_record.upload_date if latest_record else "---"

    return render_template('admin.html', all_records=all_records, user_latest_uploads=user_latest_uploads)

@app.route('/uploads/<filename>')
@login_required
def uploaded_file(filename):
    """アップロードされたファイルの表示（管理者またはアップロード者のみ）"""
    record = RunRecord.query.filter_by(filename=filename).first_or_404()

    # 管理者か、または記録のアップロード者本人のみ許可
    if not current_user.is_admin and record.user_id != current_user.id:
        flash('このファイルへのアクセス権限がありません。', 'danger')
        return redirect(url_for('index'))
    
    # ファイルを安全に表示
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == '__main__':
    # 開発サーバーの実行
    app.run(debug=True)