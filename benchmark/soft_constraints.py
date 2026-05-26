import pandas as pd
import itertools
from collections import Counter
import config

def calculate_distance_fairness_score(df_can_bo, df_flat):
    """
    Tính điểm công bằng khoảng cách di chuyển giữa các cán bộ.
    
    Ràng buộc: Khoảng cách di chuyển của mỗi cán bộ nên gần bằng nhau
    (công bằng trong phân bổ khoảng cách di chuyển)
    
    Args:
        df_can_bo: DataFrame chứa thông tin cán bộ
        df_flat: DataFrame trải phẳng chứa thông tin chi tiết từng ca (sau khi explode)
    
    Returns:
        Tuple (penalty_score, report_dict) với penalty_score là điểm phạt 
        và report_dict chứa chi tiết tính toán
    """
    
    # Lấy hàm tính khoảng cách từ cơ sở
    def get_distance(row):
        if row['Co_So'] == 'Cơ sở 1': return row['KC_CS1']
        if row['Co_So'] == 'Cơ sở 2': return row['KC_CS2']
        return 0
    
    # Tính khoảng cách cho từng ca (nếu chưa có)
    if 'Khoang_Cach_Ca' not in df_flat.columns:
        df_flat['Khoang_Cach_Ca'] = df_flat.apply(get_distance, axis=1)
    
    # Tính tổng khoảng cách cho mỗi cán bộ
    distance_by_staff = df_flat.groupby('MS_CB')['Khoang_Cach_Ca'].sum()
    
    # Đảm bảo tất cả cán bộ được tính (kể cả những người có khoảng cách = 0)
    all_staff_distance = distance_by_staff.reindex(df_can_bo['MS_CB'], fill_value=0)
    
    # Tính trung bình khoảng cách
    mu_distance = all_staff_distance.sum() / len(df_can_bo) if len(df_can_bo) > 0 else 0
    
    # Tính tổng độ lệch tuyệt đối so với trung bình
    total_distance_deviation = abs(all_staff_distance - mu_distance).sum()
    
    # Tính điểm phạt
    penalty_score = total_distance_deviation * config.WEIGHT_DISTANCE_FAIRNESS
    
    # Tổng khoảng cách toàn bộ
    total_distance_all = all_staff_distance.sum()
    
    # Tạo báo cáo chi tiết
    report = {
        'penalty': round(penalty_score, 2),
        'total_deviation': round(total_distance_deviation, 2),
        'mu_distance': round(mu_distance, 2),
        'total_distance': round(total_distance_all, 2),
        'staff_distances': {cb_id: round(dist, 2) for cb_id, dist in all_staff_distance.items()},
        'details': f"Tổng độ lệch khoảng cách: {round(total_distance_deviation, 2)} km. "
                  f"Trung bình khoảng cách (mu): {round(mu_distance, 2)} km"
    }
    
    return penalty_score, report

def evaluate_soft_constraints(df_can_bo, df_ca_thi, df_lich_truc):
    """
    Tính toán điểm phạt (Penalty) dựa trên các ràng buộc mềm.
    Trả về (Tổng điểm, Chi tiết từng hạng mục)
    """
    print("[INFO] Đang tính toán điểm phạt (Soft Constraints)...")
    
    report = {}
    total_penalty = 0
    
    # =========================================================================
    # TIỀN XỬ LÝ: Tạo bảng dữ liệu trải phẳng (Flattened Data)
    # =========================================================================
    # 1. Trải phẳng danh sách cán bộ
    df_flat = df_lich_truc.explode('DS_Can_Bo').rename(columns={'DS_Can_Bo': 'MS_CB'})
    df_flat = df_flat.dropna(subset=['MS_CB'])
    
    # 2. Map thông tin từ file Cán bộ (Tuổi, Giới tính, Khoảng cách) vào df_flat
    df_flat = pd.merge(df_flat, df_can_bo, on='MS_CB', how='left')
    
    # Đếm số ca của từng người (Series)
    shift_counts = df_flat['MS_CB'].value_counts()
    
    # Chỉ số cơ bản
    total_shifts = len(df_flat)
    total_staff = len(df_can_bo)
    mu = total_shifts / total_staff if total_staff > 0 else 0

    # =========================================================================
    # RB4: Công bằng - Độ lệch so với trung bình (mu)
    # =========================================================================
    # Tính số ca cho cả những người = 0 (bằng cách reindex)
    all_shift_counts = shift_counts.reindex(df_can_bo['MS_CB'], fill_value=0)
    
    total_deviation = abs(all_shift_counts - mu).sum()
    penalty_rb4 = total_deviation * config.WEIGHT_FAIRNESS
    
    total_penalty += penalty_rb4
    report['RB4_CongBang'] = {
        'score': round(penalty_rb4, 2), 
        'details': f"Tổng độ lệch: {round(total_deviation, 2)} ca (Trung bình mu = {round(mu, 2)})"
    }

    # =========================================================================
    # RB5 : Ít nhất 1 ca - Bỏ sót người
    # =========================================================================
    staff_with_zero_shifts = (all_shift_counts == 0).sum()
    penalty_rb5 = staff_with_zero_shifts * config.WEIGHT_MIN_SHIFT
    
    total_penalty += penalty_rb5
    report['RB5_ItNhat1Ca'] = {
        'score': penalty_rb5,
        'details': f"Có {staff_with_zero_shifts} cán bộ không được phân công ca nào."
    }

    # =========================================================================
    # RB6: Khoảng cách di chuyển
    # =========================================================================
    def get_distance(row):
        if row['Co_So'] == 'Cơ sở 1': return row['KC_CS1']
        if row['Co_So'] == 'Cơ sở 2': return row['KC_CS2']
        return 0

    df_flat['Khoang_Cach_Ca'] = df_flat.apply(get_distance, axis=1)
    total_distance = df_flat['Khoang_Cach_Ca'].sum()
    penalty_rb6 = total_distance * config.WEIGHT_DISTANCE
    
    total_penalty += penalty_rb6
    report['RB6_KhoangCach'] = {
        'score': round(penalty_rb6, 2),
        'details': f"Tổng quãng đường di chuyển: {round(total_distance, 2)} km."
    }
    
    # =========================================================================
    # RB7: Công bằng khoảng cách di chuyển giữa các cán bộ
    # =========================================================================
    penalty_rb7, rb7_report = calculate_distance_fairness_score(df_can_bo, df_flat)
    total_penalty += penalty_rb7
    report['RB7_CongBangKhoangCach'] = {
        'score': rb7_report['penalty'],
        'details': rb7_report['details']
    }
    
    # =========================================================================
    # RB8: Cùng cơ sở nếu gác nhiều ca/ngày
    # =========================================================================
    penalty_rb8 = 0
    rb8_violations = 0
    grouped_daily = df_flat.groupby(['MS_CB', 'Ngay_Goc'])
    
    for (cb, date), group in grouped_daily:
        if len(group) >= 2:
            unique_facilities = group['Co_So'].nunique()
            if unique_facilities > 1:
                rb8_violations += 1
                penalty_rb8 += config.WEIGHT_SAME_DAY_DIFF_FACILITY
                
    total_penalty += penalty_rb8
    report['RB8_NhieuCaCungNgayKhacCoSo'] = {
        'score': penalty_rb8,
        'details': f"Vi phạm {rb8_violations} lần (gác >= 2 ca/ngày nhưng phải chạy khác cơ sở)."
    }

    # =========================================================================
    # RB9: Tránh trực 2 ca liên tiếp
    # =========================================================================
    penalty_rb9 = 0
    rb9_violations = 0
    
    # Thay 'Thời gian' bằng 'Thoi_diem_bat_dau' để sort đúng hoặc dùng MS_CA
    df_sorted = df_flat.sort_values(by=['MS_CB', 'Ngay_Goc', 'MS_CA'])
    grouped_sorted = df_sorted.groupby(['MS_CB', 'Ngay_Goc'])
    
    for (cb, date), group in grouped_sorted:
        # Sửa lại logic: lấy array của nhóm này và điều kiện lớn hơn hoặc bằng 2 ca
        if len(group) >= 2:
            suffix_array = pd.to_numeric(group['MS_CA'].str.split('_').str[-1], errors='coerce').values
            for i in range(1, len(suffix_array)):
                prev_end = suffix_array[i-1]
                curr_start = suffix_array[i]
                if pd.notna(prev_end) and pd.notna(curr_start):
                    if (curr_start - prev_end) == 1:
                        rb9_violations += 1
                        penalty_rb9 += config.WEIGHT_CONSECUTIVE_SHIFTS
                        
    total_penalty += penalty_rb9
    report['RB9_NghiNgoiChuaDu'] = {
        'score': penalty_rb9,
        'details': f"Vi phạm {rb9_violations} lần trực 2 ca liên tiếp."
    }

    # =========================================================================
    # RB10: Ưu tiên người lớn tuổi (> 45 tuổi không nên gác nhiều hơn mu)
    # =========================================================================
    # Đổi tên biến tránh đụng độ với RB6 Khoảng cách ở trên
    penalty_age = 0
    age_violations = 0
    
    for cb_row in df_can_bo.to_dict('records'):
        if cb_row['Tuoi'] > config.AGE_THRESHOLD:
            cb_id = cb_row['MS_CB']
            ca_thuc_te = all_shift_counts.get(cb_id, 0)
            if ca_thuc_te > mu:
                extra_shifts = ca_thuc_te - mu
                age_violations += 1
                penalty_age += extra_shifts * config.WEIGHT_AGE_PRIORITY
                
    total_penalty += penalty_age
    report['RB10_UuTienNguoiLonTuoi'] = {
        'score': round(penalty_age, 2),
        'details': f"Có {age_violations} cán bộ >{config.AGE_THRESHOLD}t bị xếp quá số ca trần."
    }

    # =========================================================================
    # RB11 (3đ): Đa dạng cộng sự (Hạn chế 2 người gác chung >= 3 lần)
    # =========================================================================
    all_pairs = []
    for ds in df_lich_truc['DS_Can_Bo']:
        if len(ds) >= 2:
            # Sắp xếp để cặp (A, B) và (B, A) được tính là một
            sorted_ds = sorted(ds)
            all_pairs.extend(itertools.combinations(sorted_ds, 2))
            
    pair_counts = Counter(all_pairs)
    frequent_pairs = {pair: count for pair, count in pair_counts.items() if count >= config.MAX_PARTNER_REPETITION}
    
    rb11_violations = len(frequent_pairs)
    penalty_rb11 = rb11_violations * config.WEIGHT_PARTNER_DIVERSITY
    
    total_penalty += penalty_rb11
    report['RB11_DaDangCongSu'] = {
        'score': penalty_rb11,
        'details': f"Có {rb11_violations} cặp đôi phải gác chung với nhau >= {config.MAX_PARTNER_REPETITION} lần."
    }

    # # =========================================================================
    # # RB14 (2đ): Hạn chế gác Thứ 7, Chủ Nhật
    # # =========================================================================
    # weekend_shifts = df_flat[df_flat['Thu'].isin(['Thứ 7', 'Chủ Nhật'])]
    # total_weekend_assignments = len(weekend_shifts)
    # penalty_rb14 = total_weekend_assignments * config.WEIGHT_WEEKEND
    
    # total_penalty += penalty_rb14
    # report['RB14_HanCheCuoiTuan'] = {
    #     'score': penalty_rb14,
    #     'details': f"Tổng số lượt cán bộ phải gác vào Thứ 7/Chủ Nhật: {total_weekend_assignments} lượt."
    # }

    # # =========================================================================
    # # RB5 (1đ): Hạn chế nữ
    # # =========================================================================
    # '''
    # female_shifts = df_flat[df_flat['Gioi_Tinh'] == 'Nữ']
    # total_female_assignments = len(female_shifts)
    # penalty_rb5 = total_female_assignments * config.WEIGHT_GENDER_BALANCE
    
    # total_penalty += penalty_rb5
    # report['RB5_HanCheNu'] = {
    #     'score': penalty_rb5,
    #     'details': f"Tổng số lượt cán bộ Nữ phải gác: {total_female_assignments} lượt."
    # } '''

    return total_penalty, report


# Khối chạy thử độc lập
if __name__ == "__main__":
    from data_loader import load_data
    cb, ca, lich = load_data()
    diem_phat, bao_cao = evaluate_soft_constraints(cb, ca, lich)
    
    print("\n=== KẾT QUẢ SOFT CONSTRAINTS ===")
    for rule, info in bao_cao.items():
        print(f"[-] {rule:<30} | Phạt: {info['score']:>7} điểm | {info['details']}")
    print("-" * 50)
    print(f"TỔNG ĐIỂM PHẠT: {round(diem_phat, 2)}")