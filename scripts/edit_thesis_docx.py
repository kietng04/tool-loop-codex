from copy import deepcopy
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph


DOCX_PATH = Path("/Users/kietnguyen/Documents/New project/.thesis-loop/output/latest-review-source.docx")
TODAY_STR = date.today().strftime("%d/%m/%Y")


def insert_paragraph_after(paragraph, text="", style=None):
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    new_para = Paragraph(new_p, paragraph._parent)
    if style:
        new_para.style = style
    if text:
        new_para.add_run(text)
    return new_para


def clear_paragraph(paragraph):
    p = paragraph._p
    for child in list(p):
        if child.tag.endswith("}pPr"):
            continue
        p.remove(child)


def set_paragraph_text(paragraph, text, style=None, alignment=None, bold=False, italic=False):
    if style:
        paragraph.style = style
    if alignment is not None:
        paragraph.alignment = alignment
    clear_paragraph(paragraph)
    run = paragraph.add_run(text)
    run.bold = bold
    run.italic = italic
    return paragraph


def set_multiline_paragraph(paragraph, heading, items):
    clear_paragraph(paragraph)
    paragraph.add_run(heading)
    for item in items:
        paragraph.add_run("\n- " + item)


def delete_paragraph(paragraph):
    p = paragraph._element
    p.getparent().remove(p)
    paragraph._p = paragraph._element = None


def clone_run_style(source_run, target_run):
    target_run.bold = source_run.bold
    target_run.italic = source_run.italic
    target_run.underline = source_run.underline
    if source_run.style:
        target_run.style = source_run.style
    if source_run._element.rPr is not None:
        target_run._element.rPr = deepcopy(source_run._element.rPr)


def format_reference(paragraph, segments):
    clear_paragraph(paragraph)
    for text, italic in segments:
        run = paragraph.add_run(text)
        run.italic = italic


def ensure_page_field(paragraph):
    clear_paragraph(paragraph)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)


def qn(tag):
    prefix, tagroot = tag.split(":")
    uri_map = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "xml": "http://www.w3.org/XML/1998/namespace",
    }
    return f"{{{uri_map[prefix]}}}{tagroot}"


def normalize_fonts(doc):
    for paragraph in doc.paragraphs:
        for run in paragraph.runs:
            run.font.name = "Times New Roman"
            run.font.color.rgb = None
            rpr = run._element.get_or_add_rPr()
            rfonts = rpr.rFonts
            if rfonts is None:
                rfonts = OxmlElement("w:rFonts")
                rpr.append(rfonts)
            rfonts.set(qn("w:ascii"), "Times New Roman")
            rfonts.set(qn("w:hAnsi"), "Times New Roman")
            color = rpr.color
            if color is None:
                color = OxmlElement("w:color")
                rpr.append(color)
            color.set(qn("w:val"), "000000")
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.font.name = "Times New Roman"


def main():
    doc = Document(DOCX_PATH)
    paragraphs = doc.paragraphs

    # Footer: keep current page field at bottom-right.
    for section in doc.sections:
        section.footer_distance = section.footer_distance
        footer_para = section.footer.paragraphs[0]
        ensure_page_field(footer_para)
        if section.different_first_page_header_footer and section.first_page_footer.paragraphs:
            first_footer_para = section.first_page_footer.paragraphs[0]
            clear_paragraph(first_footer_para)
            first_footer_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    # Center and standardize chapter headings.
    for idx in [50, 78, 104, 181, 219, 248, 265, 274]:
        paragraphs[idx - 1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for idx in [15, 24, 34, 47, 48, 49]:
        text = paragraphs[idx - 1].text
        if text.startswith("Chương"):
            paragraphs[idx - 1].text = "CHƯƠNG" + text[len("Chương"):]

    # Headings.
    heading_updates = {
        82: "2.2. Kiến trúc vi dịch vụ và cổng API (API Gateway)",
        141: "3.7. Thiết kế phần dịch vụ phía máy chủ theo kiến trúc vi dịch vụ",
        142: "3.7.1. Cổng API (API Gateway)",
        146: "3.7.2. Dịch vụ người dùng (user-service)",
        148: "3.7.3. Dịch vụ lịch hẹn (appointment-service)",
        149: "3.7.4. Dịch vụ hồ sơ y tế (medical-service)",
        150: "3.7.5. Dịch vụ tư vấn trực tuyến (consultation-service)",
        151: "3.7.6. Dịch vụ thanh toán (payment-service)",
        152: "3.7.7. Dịch vụ hỗ trợ hội thoại (chatbot-service)",
        191: "4.4. Hiện thực quản lý lịch hẹn và vòng đời lịch hẹn",
        209: "4.9. Hiện thực bảng điều khiển và báo cáo quản trị",
        213: "4.10. Hiện thực hệ thống hội thoại tự động (chatbot) như mô-đun bổ trợ",
        216: "4.11. Hiện thực môi trường chạy cục bộ/phát triển",
        223: "5.2. Kiểm thử hợp đồng và độ bao phủ tuyến định tuyến",
        226: "5.3. Kiểm thử đầu cuối theo vai trò",
    }
    for idx, text in heading_updates.items():
        set_paragraph_text(paragraphs[idx - 1], text, style=paragraphs[idx - 1].style.name)

    # Content revisions.
    content_updates = {
        56: "Bên cạnh các chức năng cốt lõi, dự án còn tích hợp thêm các thành phần mở rộng như tư vấn trực tuyến thời gian thực và hệ thống hội thoại tự động (chatbot) hỗ trợ. Nhờ đó, đề tài không chỉ mô tả một ứng dụng đặt lịch đơn giản mà còn phản ánh xu hướng phát triển hệ thống số trong môi trường y tế theo hướng kết nối, linh hoạt và từng bước tăng cường năng lực hỗ trợ thông tin.",
        61: "2. Mô tả kiến trúc tổng thể của hệ thống, bao gồm phần giao diện người dùng đa vai trò, cổng API (API Gateway), cơ chế phát hiện dịch vụ, các dịch vụ vi mô theo miền nghiệp vụ và hạ tầng hỗ trợ.",
        66: "Đối tượng nghiên cứu của khóa luận là hệ thống Clinic Booking được tổ chức dưới dạng kho mã nguồn tập trung, trong đó phần giao diện người dùng được xây dựng bằng React và phần dịch vụ phía máy chủ được triển khai theo mô hình microservice (vi dịch vụ) với Spring Boot và Spring Cloud. Khóa luận tập trung vào các thành phần đã hiện diện rõ trong mã nguồn và có thể xác minh bằng mã, cấu hình hoặc kiểm thử.",
        72: "Đối với phần cơ sở lý thuyết và tổng quan nghiên cứu, phương pháp sử dụng là tổng hợp, đối chiếu và khái quát hóa từ các tài liệu học thuật, tài liệu chính thống của nền tảng công nghệ và các công trình liên quan. Ngoài ra, khóa luận còn dựa vào kết quả kiểm thử và các tài liệu khắc phục sự cố để đánh giá mức độ hoàn thiện của hệ thống và nhận diện những hạn chế còn tồn tại.",
        75: "Ngoài ra, đề tài không chỉ mô tả chức năng ở mức bề mặt mà còn xem xét các lớp bằng chứng kỹ thuật đi kèm như hợp đồng định tuyến, kiểm thử đầu cuối, tài liệu khắc phục lỗi và trạng thái tích hợp hiện tại. Cách tiếp cận này giúp phần đánh giá có căn cứ rõ ràng hơn, đồng thời phù hợp với mục tiêu của một khóa luận xây dựng hệ thống.",
        83: "Kiến trúc vi dịch vụ là cách tổ chức hệ thống phần mềm thành nhiều dịch vụ nhỏ, trong đó mỗi dịch vụ phụ trách một miền chức năng tương đối độc lập và giao tiếp với nhau qua mạng. So với kiến trúc đơn khối, vi dịch vụ tạo điều kiện cho việc tách biệt trách nhiệm, triển khai theo từng dịch vụ, mở rộng độc lập và thuận lợi hơn trong quá trình bảo trì đối với các hệ thống có nhiều miền nghiệp vụ.",
        84: "Tuy nhiên, việc áp dụng kiến trúc vi dịch vụ cũng làm tăng độ phức tạp tổng thể của hệ thống. Các vấn đề như định tuyến yêu cầu, xác thực tập trung, phát hiện dịch vụ, theo dõi lỗi và quản lý giao tiếp giữa các dịch vụ trở nên quan trọng hơn nhiều so với trong mô hình đơn khối. Vì vậy, cổng API (API Gateway) thường được sử dụng như một lớp trung gian để tập trung xử lý định tuyến, xác thực, CORS, circuit breaker và cung cấp một điểm vào thống nhất cho phần giao diện người dùng. Các hướng dẫn của NIST về bảo mật hệ thống vi dịch vụ nhấn mạnh vai trò của gateway, cơ chế phát hiện dịch vụ, giao tiếp an toàn và các mẫu tăng cường khả năng chịu lỗi trong môi trường phân tán [3]. Ở mức nền tảng hơn, REST của Fielding là cơ sở quan trọng để hiểu logic yêu cầu - phản hồi và cách tổ chức giao tiếp trên nền web [4].",
        92: "Đối với các chức năng tư vấn trực tuyến hoặc trao đổi giữa bác sĩ và bệnh nhân, giao tiếp HTTP thuần túy thường không đủ để tạo trải nghiệm thời gian thực. WebSocket (giao thức giao tiếp hai chiều duy trì kết nối) cho phép client và server trao đổi dữ liệu liên tục, nhờ đó thông tin mới có thể được đẩy ngay khi phát sinh. Trên nền WebSocket, STOMP (Simple Text Oriented Messaging Protocol - giao thức nhắn tin định hướng văn bản đơn giản) thường được sử dụng như một giao thức tầng ứng dụng để tổ chức thao tác subscribe và publish theo từng chủ đề rõ ràng hơn.",
        99: "Một hệ thống quản lý phòng khám thường cần bao phủ tối thiểu các nhóm chức năng sau: quản lý tài khoản và vai trò người dùng; quản lý lịch khám và nguồn lực; quản lý hồ sơ y tế; hỗ trợ tương tác giữa bác sĩ và bệnh nhân; và theo dõi thanh toán, báo cáo vận hành. Việc phân tách rõ các nhóm chức năng này giúp quá trình thiết kế, hiện thực và đánh giá hệ thống bám sát đặc thù nghiệp vụ của môi trường phòng khám.",
        103: "Trong phạm vi khóa luận này, phần tổng quan nghiên cứu được đối chiếu với một số công trình và tổng quan tiêu biểu như Bảng 2.1. Có thể thấy phần lớn các nghiên cứu tập trung chủ yếu vào một số nhóm nội dung như đặt lịch trực tuyến, quản lý hồ sơ bệnh án hoặc kiến trúc hệ thống thông tin y tế, trong khi ít công trình trình bày đồng thời cả góc nhìn nghiệp vụ, hiện thực vi dịch vụ và lớp bằng chứng kiểm thử cho một hệ thống nhiều vai trò.",
        126: "Ngoài các yêu cầu chức năng, hệ thống cần đáp ứng một số yêu cầu phi chức năng cơ bản. Thứ nhất là khả năng mở rộng, thể hiện qua việc tách phần dịch vụ phía máy chủ thành nhiều dịch vụ theo miền nghiệp vụ. Thứ hai là tính sẵn sàng và khả năng chịu lỗi ở mức cơ bản, được hỗ trợ bởi gateway, cơ chế thử lại và circuit breaker. Thứ ba là khả năng kiểm chứng, thể hiện qua việc hệ thống có nhiều lớp kiểm thử và tài liệu khắc phục sự cố tương ứng. Cuối cùng là khả năng bảo trì, được phản ánh qua việc tách mô-đun tương đối rõ ở cả phần giao diện người dùng và phần dịch vụ phía máy chủ.",
        128: "Kiến trúc tổng thể của hệ thống được tổ chức theo mô hình giao diện người dùng đa vai trò kết nối tới cổng API (API Gateway), từ đó định tuyến đến các dịch vụ vi mô theo miền và các thành phần hạ tầng phụ trợ. Cách tổ chức này giúp hệ thống duy trì một điểm vào thống nhất ở phía người dùng, đồng thời cho phép từng miền nghiệp vụ được quản lý và triển khai tương đối độc lập.",
        132: "Phần giao diện người dùng của hệ thống được tổ chức theo hướng lấy vai trò làm trung tâm, nghĩa là cấu trúc màn hình và điều hướng xoay quanh vai trò sử dụng. Bộ định tuyến (router) tập trung nằm ở App.jsx, nơi hệ thống khai báo các tuyến công khai, tuyến sau xác thực và các khu vực bảng điều khiển (dashboard) dành cho từng nhóm người dùng.",
        133: "Cấu trúc điều hướng trong App.jsx còn cho thấy hệ thống áp dụng cơ chế tải chậm cho phần lớn màn hình, qua đó giảm tải khởi tạo ban đầu và tách biệt các khu vực chức năng theo từng miền giao diện.",
        135: "Luồng điều hướng được bảo vệ bởi ProtectedRoute và ProtectedDashboardPage. Thông tin đăng nhập được lưu trong authStore với các trường như user, token, refreshToken và isAuthenticated, từ đó lớp giao diện có thể kiểm tra điều kiện truy cập trước khi cho phép người dùng đi sâu vào từng nhóm chức năng.",
        136: "Điểm đáng chú ý là cơ chế phân quyền ở giao diện không chỉ giới hạn ở việc ẩn hoặc hiện menu. Các tuyến định tuyến (route) như /find-doctors, /appointments/book, /payments, /patient/consultations, /doctor/consultations hoặc các khu vực quản trị đều được gắn ràng buộc vai trò tương ứng, nhờ đó giảm nguy cơ người dùng truy cập sai phạm vi nghiệp vụ ngay từ lớp giao diện.",
        139: "Ở lớp API, hệ thống tổ chức thành ba tầng: lớp lõi (core) cho axios client và xử lý làm mới token; lớp bao (wrapper) để lựa chọn giữa dịch vụ thật và chế độ mô phỏng; và nhóm realApis cho các lời gọi đến từng miền nghiệp vụ cụ thể.",
        140: "Cơ chế persist trong authStore cho thấy phần giao diện người dùng chủ động duy trì phiên làm việc giữa các lần tải lại trang, trong khi interceptor ở createApiClient đảm nhiệm việc gắn token, xử lý làm mới token và điều phối lỗi xác thực ở mức dùng chung.",
        143: "Cổng API (API Gateway) là điểm vào tập trung của hệ thống. Tệp cấu hình application.yml cho thấy gateway định tuyến theo nhóm Path đến từng dịch vụ phía sau. Chẳng hạn, nhóm /api/auth/** được chuyển đến user-service, trong khi các nhóm tuyến khác được phân phối tới appointment-service, medical-service, consultation-service hoặc payment-service theo miền nghiệp vụ tương ứng.",
        144: "Gateway cũng bổ sung các header như X-User-Id, X-User-Role, X-User-Email và X-Correlation-Id, nhờ đó các dịch vụ phía sau có thể tái sử dụng ngữ cảnh xác thực mà không cần tự phân tích lại JWT ở mọi điểm truy cập.",
        145: "Việc khai báo globalcors, default-filters và các cấu hình resilience4j ngay tại gateway cho thấy lớp này còn đóng vai trò thực thi các chính sách dùng chung của toàn hệ thống. Ở môi trường phát triển, gateway cho phép nhiều origin cục bộ như localhost:3000, localhost:5173 hoặc localhost:4173, đồng thời áp dụng circuit breaker riêng cho từng nhóm dịch vụ. Điều này phản ánh định hướng thiết kế trong đó gateway là lớp biên chịu trách nhiệm ổn định hóa yêu cầu trước khi yêu cầu đi sâu vào các miền nghiệp vụ.",
        147: "Về bảo mật, dịch vụ người dùng được cấu hình theo hướng phi trạng thái, chèn JwtAuthenticationFilter trước UsernamePasswordAuthenticationFilter và cho phép một số tuyến công khai như /api/auth/**, /actuator/** cùng các điểm truy cập nội bộ phục vụ giao tiếp giữa các dịch vụ. Một điểm đáng chú ý là cơ chế phân quyền hiện tại mang tính kết hợp: Spring Security và JWT đảm nhiệm xác thực cũng như kiểm tra vai trò ở mức khung, trong khi quyền chi tiết chủ yếu được ánh xạ theo role trong từng dịch vụ, chưa hướng tới một cơ chế ACL động hoàn toàn.",
        154: "Hệ thống có mối liên kết rõ giữa phần giao diện người dùng, gateway và các dịch vụ miền. Có thể khái quát quan hệ này bằng bảng sau:",
        155: "Ở chiều dịch vụ phía máy chủ, các dịch vụ cũng cho thấy mức độ tích hợp liên miền khá rõ. Chẳng hạn, medical-service cần tham chiếu dữ liệu lịch hẹn khi tạo hồ sơ y tế; payment-service cần đồng bộ trạng thái với appointment-service; còn consultation-service và chatbot-service sử dụng thêm các thành phần hỗ trợ để hoàn thiện trải nghiệm người dùng.",
        156: "Từ góc nhìn tích hợp, gateway đóng vai trò như một lớp giao kèo trung gian giữa phần giao diện người dùng và kiến trúc vi dịch vụ phía sau. Lớp giao diện chỉ làm việc với một địa chỉ gốc thống nhất, trong khi các dịch vụ miền tiếp tục duy trì ranh giới riêng về dữ liệu và logic nghiệp vụ.",
        170: "Tổ chức dữ liệu theo hướng này cho phép hệ thống duy trì ranh giới rõ giữa từng miền, đồng thời vẫn có thể liên hệ logic giữa các thực thể khi cần. Chẳng hạn, một lịch hẹn có thể tham chiếu tới người dùng, thanh toán và hồ sơ y tế mà không làm mờ ranh giới sở hữu dữ liệu của từng dịch vụ.",
        176: "Sau khi lịch hẹn diễn ra, bác sĩ có thể tạo hồ sơ y tế trong medical-service. Khi đó, dịch vụ không chỉ lưu chẩn đoán mà còn có thể đối chiếu lịch hẹn, kiểm tra danh tính bác sĩ và xác nhận ngữ cảnh nghiệp vụ trước khi chấp nhận bản ghi mới.",
        178: "Bệnh nhân tạo một yêu cầu tư vấn mới gửi tới consultation-service. Bác sĩ có thể chấp nhận hoặc từ chối yêu cầu. Khi phiên tư vấn (consultation) được chấp nhận, việc gửi tin nhắn có thể được thực hiện qua REST kết hợp với WebSocket/STOMP để duy trì cập nhật thời gian thực cho các phía tham gia.",
        180: "Khi bệnh nhân cần thanh toán cho một lịch hẹn, phần giao diện người dùng gửi yêu cầu tạo thanh toán tới payment-service. Dịch vụ này khởi tạo đơn thanh toán, tạo URL thanh toán MoMo, đồng bộ trạng thái giao dịch và cập nhật lại lịch hẹn khi có kết quả phù hợp.",
        183: "Chức năng xác thực được hiện thực đồng thời ở phần giao diện người dùng, cổng API (API Gateway) và dịch vụ người dùng (user-service). Ở lớp giao diện, các trang đăng nhập, đăng ký, quên mật khẩu và đặt lại mật khẩu được tổ chức thành một nhóm luồng tương đối tách biệt so với các khu vực sau xác thực.",
        184: "Ở phần dịch vụ phía máy chủ, AuthController cung cấp ba điểm truy cập cốt lõi là đăng ký, đăng nhập và làm mới token. AuthServiceImpl chịu trách nhiệm tạo access token và refresh token, trong khi các thành phần bảo mật khác phối hợp để xác minh người dùng và duy trì trạng thái xác thực theo hướng phi trạng thái.",
        186: "Sau khi đăng nhập, người dùng có thể truy cập các trang hồ sơ trong nhóm pages/profile. Ở lớp dịch vụ phía máy chủ, ProfileController cung cấp các thao tác lấy hồ sơ, cập nhật hồ sơ, đổi mật khẩu, thay đổi ảnh đại diện và quản lý cài đặt thông báo.",
        187: "Đối với thành viên gia đình, hệ thống sử dụng thực thể FamilyMember gắn với User theo quan hệ nhiều-một. Mô-đun này có ý nghĩa thực tiễn vì cho phép bệnh nhân quản lý thông tin của người thân trong cùng một tài khoản sử dụng.",
        189: "Ở phía giao diện người dùng, luồng này được triển khai trong các trang như tìm bác sĩ, đặt lịch và lịch hẹn. Giao diện của bệnh nhân điều hướng tới các tuyến /find-doctors, /appointments/book và /appointments, qua đó hình thành một chuỗi thao tác tương đối liền mạch từ tìm kiếm đến xác nhận lịch hẹn.",
        193: "Việc hỗ trợ searchAppointments với nhiều điều kiện tìm kiếm cũng là một điểm quan trọng cho vận hành thực tế, vì bác sĩ và quản trị viên thường cần truy xuất lịch sử cuộc hẹn theo nhiều tiêu chí nghiệp vụ khác nhau.",
        196: "Điểm nổi bật của MedicalRecordServiceImpl là dịch vụ này không ghi hồ sơ theo cách tách rời hoàn toàn, mà có bước kiểm tra liên kết với lịch hẹn và danh tính bác sĩ.",
        200: "Mô-đun tư vấn trực tuyến là một trong những phần thể hiện rõ nhất sự kết hợp giữa nghiệp vụ và công nghệ thời gian thực. Ở phía giao diện người dùng, hệ thống có danh sách consultation, biểu mẫu tạo yêu cầu tư vấn và màn hình trao đổi cho cả bệnh nhân lẫn bác sĩ. Ở phía dịch vụ phía máy chủ, ConsultationController cung cấp các thao tác tạo yêu cầu, xem chi tiết, lấy danh sách theo bệnh nhân hoặc bác sĩ, chấp nhận, từ chối, hoàn thành hoặc hủy consultation.",
        201: "consultation-service còn cấu hình WebSocket qua WebSocketConfig với endpoint /ws, application prefix /app và broker prefix /topic. Tuy nhiên, khi phân tích sâu hơn, có thể thấy cách hiện thực hiện tại ưu tiên sử dụng REST để tiếp nhận và lưu tin nhắn, sau đó MessageServiceImpl phát thông tin qua WebSocket đến các client đang theo dõi cùng consultation.",
        202: "Trong mã nguồn hiện tại, nhánh @MessageMapping(\"/consultation/{consultationId}/send\") vẫn có ghi chú cho thấy xác thực WebSocket cho hướng gửi trực tiếp chưa phải là phần hoàn thiện nhất; vì vậy, REST hiện là phương án được khuyến nghị cho luồng nghiệp vụ ổn định. Cách tiếp cận này giúp giữ luồng lưu trữ trong một đường đi nhất quán, đồng thời vẫn bảo đảm khả năng cập nhật thời gian thực cho giao diện.",
        207: "Thanh toán là mô-đun có mức độ hiện thực khá rõ trong cả mã nguồn và tài liệu nội bộ. PaymentController cho phép tạo thanh toán, xem thanh toán theo orderId, tải biên lai PDF, cập nhật hoặc hủy thanh toán, xem thanh toán theo appointmentId, xem lịch sử thanh toán của bệnh nhân và xuất lịch sử dưới dạng CSV. Điều này cho thấy mô-đun thanh toán không chỉ dừng ở bước khởi tạo giao dịch mà còn bao phủ các nhu cầu theo dõi và hậu kiểm.",
        210: "Hệ thống có các bảng điều khiển (dashboard) riêng cho bệnh nhân, bác sĩ và quản trị viên. Trong đó, bảng điều khiển quản trị được mở rộng bởi các trang quản lý người dùng, bác sĩ, phòng khám, dịch vụ, phòng và báo cáo. Từ góc độ kiến trúc, phần này cho thấy hệ thống không chỉ hỗ trợ tác vụ cá nhân mà còn chú ý đến vận hành ở cấp tổ chức.",
        211: "Tài liệu nội bộ về lỗi 503 trên bảng điều khiển quản trị cũng phản ánh một khía cạnh quan trọng: khi các dịch vụ phụ tạm thời gián đoạn, khu vực quản trị có thể chịu ảnh hưởng do phụ thuộc vào các điểm truy cập tổng hợp. Việc khắc phục bằng cơ chế thử lại ở giao diện người dùng và circuit breaker hoặc phương án dự phòng (fallback) ở phía máy chủ cho thấy nhóm phát triển đã tiếp cận theo hướng ổn định hóa trải nghiệm người dùng thay vì chỉ xử lý lỗi cục bộ.",
        212: "Ở mức hiện thực, bảng điều khiển quản trị là nơi hội tụ dữ liệu tổng hợp từ nhiều điểm truy cập thống kê và báo cáo, do đó đây cũng là khu vực bộc lộ rõ tác động của lỗi tích hợp liên dịch vụ. Việc có tài liệu khắc phục riêng cho lỗi analytics cho thấy hệ thống đã chuyển từ giai đoạn chỉ hiển thị dashboard sang giai đoạn củng cố tính ổn định khi các dịch vụ phụ trợ chưa sẵn sàng. Đây là một minh chứng quan trọng cho hướng phát triển thực dụng của dự án: ưu tiên bảo vệ trải nghiệm người dùng cuối bằng cơ chế thử lại, phương án dự phòng (fallback) và circuit breaker thay vì để lỗi nội bộ lộ trực tiếp lên giao diện quản trị.",
        214: "Hệ thống hội thoại tự động (chatbot) trong hệ thống được bố trí như một thành phần hỗ trợ trên bảng điều khiển sau xác thực. chatbot-service không thay thế các mô-đun nghiệp vụ cốt lõi mà đóng vai trò hỗ trợ truy vấn thông tin, định hướng người dùng và tăng khả năng tiếp cận thông tin nhanh. Kiến trúc của dịch vụ này gồm phân loại câu hỏi, truy hồi tri thức nội bộ, tra cứu bác sĩ hoặc phòng khám theo thời gian thực và lưu lịch sử phiên trong Redis.",
        215: "Điểm đáng chú ý là ChatOrchestratorService tổ chức chatbot theo pipeline kết hợp: trước hết xác định loại câu hỏi, sau đó quyết định xem có xử lý tra cứu trực tiếp, truy hồi tri thức nội bộ hay gọi mô hình Gemini. Nếu chưa có câu trả lời đáp ứng yêu cầu, dịch vụ còn có cơ chế phương án dự phòng (fallback). Bên cạnh đó, DoctorDirectoryService cho thấy chatbot có khả năng tra cứu bác sĩ theo thời gian thực qua user-service, còn ChatSessionStoreService cho thấy lịch sử phiên được lưu trong Redis bằng nhiều cấu trúc dữ liệu khác nhau. Cách thiết kế này phù hợp để trình bày chatbot như một mô-đun mở rộng đã hiện diện trong hệ thống và có kiểm thử riêng, nhưng không nên đặt ở vị trí trung tâm của toàn bộ khóa luận.",
        217: "Môi trường phát triển của hệ thống được hỗ trợ bởi Docker Compose. Từ góc nhìn triển khai, đây là một ưu điểm vì giúp tập hợp Eureka, Kafka, Redis, nhiều PostgreSQL và MailHog trong cùng một cấu hình khởi chạy. Phần giao diện người dùng được kết nối tới hệ thống thật qua VITE_API_BASE_URL=http://localhost:8080, đồng thời vẫn có cơ chế mô phỏng để phục vụ phát triển hoặc trình diễn khi cần.",
        218: "Tài liệu trạng thái hiện tại của dự án cũng mô tả riêng script backend/scripts/start_payment_dev.sh cho luồng MoMo sandbox, cho thấy mô-đun thanh toán đã được quan tâm ở cả khía cạnh vận hành cục bộ. Nhìn chung, hệ thống được tổ chức theo hướng có thể vận hành tương đối trọn vẹn trong môi trường phát triển; đây là một tiêu chí quan trọng khi đánh giá mức độ hoàn thiện của một đồ án xây dựng hệ thống.",
        221: "Hệ thống hiện có một lớp kiểm thử khá bao quát ở cả phần giao diện người dùng và phần dịch vụ phía máy chủ. Ở phía giao diện, package.json cho thấy dự án sử dụng Vitest cho kiểm thử đơn vị và kiểm thử thành phần, đồng thời dùng Playwright cho kiểm thử đầu cuối. Bộ kiểm thử đầu cuối được tổ chức thành nhiều nhóm như smoke, critical, feature-contract và các bộ kiểm thử theo từng vai trò người dùng. README của thư mục E2E còn xác định rõ đây là lớp kiểm soát chất lượng cho tích hợp giữa giao diện và dịch vụ phía máy chủ, sử dụng hệ thống thật và có báo cáo kết quả riêng.",
        222: "Ở phía dịch vụ phía máy chủ, mỗi dịch vụ lớn đều có thư mục src/test với nhiều lớp kiểm thử JUnit cho repository, service, controller và config. Việc kiểm thử không chỉ giới hạn ở các thao tác CRUD đơn giản mà còn bao phủ các logic quan trọng như định tuyến qua gateway, xác thực JWT, tìm kiếm lịch hẹn theo PostgreSQL, xử lý MoMo, vòng đời consultation và tạo hồ sơ y tế. Có thể xem chiến lược kiểm thử của dự án là sự kết hợp nhiều lớp: kiểm thử đơn vị và kiểm thử mức dịch vụ để khóa logic miền; kiểm thử hợp đồng để giảm lệch pha giữa giao diện với gateway; kiểm thử đầu cuối để xác minh hành vi theo vai trò; và tài liệu khắc phục sự cố để lưu lại các lỗi tích hợp đã được xử lý.",
        224: "Một trong những điểm đáng chú ý của hệ thống là sự hiện diện của lớp kiểm thử hợp đồng cho gateway. gatewayCoverage.test.js kiểm tra rằng mọi điểm truy cập do giao diện người dùng gọi tới đều được bao phủ bởi ít nhất một mẫu trong hợp đồng định tuyến của gateway. Song song với đó, gatewayPatterns.js đóng vai trò nguồn tham chiếu chuẩn đồng bộ với api-gateway/application.yml. Cách làm này có giá trị thực tiễn rõ ràng vì giảm rủi ro lệch pha giữa giao diện và lớp định tuyến phía máy chủ.",
        227: "Phần giao diện người dùng có nhiều đặc tả Playwright theo vai trò và theo luồng nghiệp vụ. Các nhóm kiểm thử nổi bật bao gồm patient-exhaustive, doctor-exhaustive, admin-exhaustive, auth-and-profile-integration, consultation-realtime, patient-payment-history-continue và patient-momo-redirect. Điều này cho thấy phạm vi kiểm thử không chỉ giới hạn trong một luồng đơn lẻ mà đã bao phủ nhiều chức năng cốt lõi.",
        228: "Riêng mô-đun consultation có báo cáo riêng cho thấy 14/14 kiểm thử đã đạt đối với các nhóm như tạo yêu cầu tư vấn, xem danh sách consultation, kiểm tra luồng làm việc của bác sĩ, trạng thái trao đổi, hiển thị chỉ báo trực tuyến và xử lý lỗi. Báo cáo này có thể sử dụng như một căn cứ quan trọng để khẳng định rằng mô-đun tư vấn trực tuyến không chỉ hiện diện trong mã nguồn mà còn đã được kiểm thử ở mức hành vi người dùng.",
        231: "Bên cạnh đó, tài liệu FIX_503_ADMIN_ANALYTICS.md phản ánh một lỗi khác ở lớp tích hợp: khi dịch vụ phụ tạm thời gián đoạn hoặc gateway đang khởi động lại, bảng điều khiển quản trị có thể nhận lỗi 503 từ điểm truy cập analytics. Giải pháp khắc phục được áp dụng ở cả giao diện và phía máy chủ, bao gồm cơ chế thử lại với exponential backoff ở giao diện và circuit breaker hoặc phương án dự phòng (fallback) ở phía máy chủ. Việc có tài liệu khắc phục chi tiết cho thấy dự án không chỉ có mã nguồn mà còn có quá trình xử lý sự cố tương đối bài bản.",
        235: "Nhóm thứ hai là các mô-đun bổ trợ có hiện thực rõ nhưng cần thêm độ sâu để tiến gần hơn tới môi trường sản xuất, chẳng hạn như thông báo, analytics nâng cao, các cơ chế phương án dự phòng (fallback) toàn diện hơn hoặc mở rộng kịch bản kiểm thử cho thanh toán.",
        236: "Nhóm thứ ba là các phần có tính mở rộng, tiêu biểu là chatbot. Mô-đun này hiện diện thực tế trong hệ thống, có controller, service, session store và kiểm thử riêng, song nên được xem như phần bổ trợ để tăng giá trị trải nghiệm hơn là phần lõi quyết định toàn bộ quy trình khám chữa bệnh.",
        241: "Ưu điểm thứ ba là hệ thống đã bắt đầu xử lý những vấn đề thường gặp ở kiến trúc phân tán như cơ chế thử lại, circuit breaker, correlation ID, hợp đồng định tuyến và tách dữ liệu theo miền. Điều này cho thấy định hướng kỹ thuật của dự án không dừng ở việc chỉ vận hành được, mà đã chuyển sang tư duy ổn định hóa và nâng cao khả năng vận hành.",
        243: "Bên cạnh các kết quả đạt được, hệ thống vẫn còn một số hạn chế. Thứ nhất, mức độ liên kết giữa phần cơ sở lý thuyết và phần phân tích kỹ thuật chưa đồng đều ở mọi tiểu mục. Thứ hai, một số phần thời gian thực trong consultation vẫn đang ở trạng thái kết hợp, nghĩa là kênh phát thông điệp thời gian thực đã rõ nhưng luồng xác thực đầy đủ cho hướng gửi tin nhắn trực tiếp qua @MessageMapping vẫn cần tiếp tục hoàn thiện.",
        244: "Thứ ba, mặc dù thanh toán đã có tích hợp MoMo sandbox và các tuyến quan trọng, phạm vi tự động hóa cho thanh toán vẫn chưa rộng bằng một số mô-đun khác. Thứ tư, chatbot tuy có kiểm thử và logic tương đối đầy đủ nhưng vẫn mang vai trò hỗ trợ, chưa đủ cơ sở để xem là thành phần trung tâm của hệ thống y tế thông minh.",
        246: "Xét trong phạm vi một đồ án xây dựng hệ thống, Clinic Booking cho thấy tiềm năng mở rộng tương đối tốt. Việc tách kiến trúc vi dịch vụ theo miền tạo điều kiện để tăng số lượng tính năng ở từng dịch vụ mà không làm gia tăng đáng kể độ phức tạp tập trung của một mã nguồn đơn khối. Cách tổ chức phần giao diện người dùng theo mô-đun nghiệp vụ và vai trò cũng thuận lợi cho việc thêm màn hình hoặc mở rộng quy trình mà không phá vỡ cấu trúc điều hướng chung.",
        251: "Một đóng góp đáng chú ý của hệ thống là không chỉ giới hạn ở mức mô tả giao diện hoặc chức năng bề mặt, mà còn thể hiện tương đối rõ các lớp hạ tầng và bằng chứng kỹ thuật đi kèm. Việc có sẵn kiểm thử hợp đồng, kiểm thử đầu cuối, kiểm thử JUnit và tài liệu khắc phục sự cố cho thấy dự án đã được phát triển theo hướng quan tâm đến tính ổn định và khả năng kiểm chứng. Trong phạm vi một đề tài tốt nghiệp đại học, đây là nền tảng phù hợp để đánh giá hệ thống ở cả góc độ thiết kế lẫn hiện thực.",
        253: "Về mặt thực tiễn, hệ thống cho thấy khả năng hỗ trợ tương đối đầy đủ các quy trình cốt lõi của một phòng khám hiện đại. Bệnh nhân có thể thực hiện các thao tác trực tuyến từ tìm bác sĩ, đặt lịch đến theo dõi thông tin sau khám. Bác sĩ có công cụ để quản lý lịch làm việc, hồ sơ y tế và tư vấn từ xa. Quản trị viên có thể theo dõi vận hành ở mức hệ thống. Bên cạnh đó, việc tích hợp thêm hệ thống hội thoại tự động (chatbot) hỗ trợ và thanh toán điện tử góp phần làm cho trải nghiệm sử dụng trở nên hoàn chỉnh hơn.",
        255: "Bên cạnh những kết quả đạt được, đề tài vẫn còn một số hạn chế. Phần cơ sở lý thuyết và tổng quan nghiên cứu đã bao quát các tài liệu nền tảng, tuy nhiên mức độ liên kết giữa lập luận học thuật và phân tích kỹ thuật ở một số tiểu mục vẫn có thể được tăng cường thêm. Một số thành phần của hệ thống, đặc biệt là phần thời gian thực nâng cao và tự động hóa kiểm thử cho thanh toán, vẫn cần tiếp tục được củng cố. Ngoài ra, các khía cạnh như giám sát hệ thống, tối ưu hiệu năng, bảo mật ở mức triển khai thực và tuân thủ các chuẩn dữ liệu y tế chưa phải là trọng tâm của mã nguồn hiện tại.",
        264: "Nhìn chung, hệ thống Clinic Booking đã đạt được một nền tảng đủ cơ sở để trở thành đối tượng của một khóa luận xây dựng hệ thống. Với việc tiếp tục hoàn thiện kiểm thử, tài liệu hóa và các cơ chế vận hành nâng cao, hệ thống có tiềm năng phát triển thành một nền tảng phần mềm có giá trị ứng dụng thực tế cao hơn trong bối cảnh quản lý khám chữa bệnh.",
    }
    for idx, text in content_updates.items():
        set_paragraph_text(paragraphs[idx - 1], text, style=paragraphs[idx - 1].style.name)

    # Replace dense enumerations with multiline structure.
    set_multiline_paragraph(
        paragraphs[68 - 1],
        "Phạm vi nghiên cứu bao gồm bốn nhóm thành phần chính:",
        [
            "Phần giao diện người dùng đa vai trò với các mô-đun xác thực, bảng điều khiển bệnh nhân, bảng điều khiển bác sĩ, bảng điều khiển quản trị viên, hồ sơ cá nhân, tìm bác sĩ, đặt lịch, lịch hẹn, hồ sơ y tế, chỉ số sức khỏe, thành viên gia đình, tư vấn trực tuyến, thông báo và thanh toán.",
            "Phần dịch vụ phía máy chủ gồm api-gateway, eureka-server, user-service, appointment-service, medical-service, consultation-service, payment-service và chatbot-service.",
            "Hạ tầng phục vụ phát triển và kiểm thử cục bộ gồm Docker Compose, Redis, Kafka, nhiều cơ sở dữ liệu PostgreSQL và MailHog.",
            "Hệ thống kiểm thử gồm kiểm thử đơn vị, kiểm thử hợp đồng, kiểm thử tích hợp và kiểm thử đầu cuối bằng Playwright.",
        ],
    )
    set_multiline_paragraph(
        paragraphs[120 - 1],
        "Các yêu cầu chức năng chính đối với bệnh nhân gồm:",
        [
            "Đăng ký, đăng nhập, làm mới token và khôi phục mật khẩu.",
            "Tìm kiếm bác sĩ và xem thông tin chuyên môn.",
            "Tạo lịch hẹn, xem lịch hẹn theo thời gian và theo dõi trạng thái.",
            "Xem hồ sơ y tế, chỉ số sức khỏe, tư vấn trực tuyến, thông báo và thanh toán.",
        ],
    )
    set_multiline_paragraph(
        paragraphs[122 - 1],
        "Các yêu cầu chức năng chính đối với bác sĩ gồm:",
        [
            "Đăng nhập và truy cập bảng điều khiển chuyên biệt.",
            "Xem lịch hẹn theo danh sách bệnh nhân hoặc theo thời gian.",
            "Quản lý lịch làm việc.",
            "Tạo và cập nhật hồ sơ y tế cho bệnh nhân.",
            "Quản lý tư vấn trực tuyến và theo dõi thông tin chuyên môn liên quan.",
        ],
    )
    set_multiline_paragraph(
        paragraphs[124 - 1],
        "Các yêu cầu chức năng chính đối với quản trị viên gồm:",
        [
            "Quản lý tài khoản người dùng.",
            "Quản lý danh sách bác sĩ.",
            "Quản lý phòng khám, dịch vụ và phòng.",
            "Xem báo cáo và bảng điều khiển tổng hợp.",
        ],
    )
    set_multiline_paragraph(
        paragraphs[158 - 1],
        "Hạ tầng cục bộ của hệ thống được mô tả trong backend/docker-compose.yml. Tệp này cho thấy hệ thống sử dụng các thành phần sau:",
        [
            "eureka-server cho cơ chế phát hiện dịch vụ.",
            "zookeeper và kafka cho hạ tầng thông điệp.",
            "redis cho bộ nhớ đệm và lưu trữ trạng thái nhanh.",
            "năm instance PostgreSQL tách biệt cho user, appointment, medical, consultation và payment.",
            "mailhog cho môi trường email phát triển.",
        ],
    )
    delete_paragraph(paragraphs[159 - 1])
    delete_paragraph(paragraphs[160 - 1])
    delete_paragraph(paragraphs[161 - 1])
    set_multiline_paragraph(
        paragraphs[166 - 1],
        "Xét ở mức logic, hệ thống xoay quanh một số thực thể chính sau:",
        [
            "User: biểu diễn danh tính người dùng, trong đó bác sĩ là một trường hợp chuyên biệt của người dùng.",
            "FamilyMember: biểu diễn người thân gắn với bệnh nhân.",
            "Appointment: biểu diễn lịch hẹn khám.",
            "MedicalRecord: biểu diễn hồ sơ khám hoặc hồ sơ y tế phát sinh từ quá trình khám.",
            "Prescription: biểu diễn đơn thuốc gắn với hồ sơ y tế.",
            "HealthMetric: biểu diễn dữ liệu theo dõi sức khỏe.",
            "Consultation và Message: biểu diễn phiên tư vấn trực tuyến và các tin nhắn trong phiên.",
            "PaymentOrder và các giao dịch liên quan: biểu diễn trạng thái thanh toán và chứng từ.",
        ],
    )
    delete_paragraph(paragraphs[167 - 1])
    delete_paragraph(paragraphs[168 - 1])
    delete_paragraph(paragraphs[169 - 1])

    # Split malformed subheadings into heading + body paragraph.
    split_heading_bodies = {
        146: "user-service là dịch vụ trung tâm về danh tính người dùng. Dịch vụ này không chỉ xử lý đăng ký, đăng nhập và refresh token mà còn quản lý hồ sơ cá nhân, cài đặt thông báo, đổi mật khẩu, ảnh đại diện, thành viên gia đình, xác minh tài khoản, thống kê người dùng và một số endpoint nội bộ cho giao tiếp service-to-service. Thực thể User chứa các thuộc tính chung của người dùng, đồng thời mở rộng thêm các trường chuyên biệt cho bác sĩ như chuyên khoa, nơi công tác, số năm kinh nghiệm, phí tư vấn và đánh giá.",
        148: "appointment-service chịu trách nhiệm quản lý lịch hẹn, lịch làm việc của bác sĩ, thông báo, phòng, phòng khám, dịch vụ và báo cáo tổng hợp. Thực thể Appointment phản ánh rõ định hướng tách miền nghiệp vụ: bản ghi cuộc hẹn lưu patientId, doctorId, dữ liệu phi chuẩn hóa như patientName, doctorName, thông tin lịch khám, loại cuộc hẹn, trạng thái, đánh giá của bệnh nhân và các trường liên kết với thanh toán như paymentStatus, paymentOrderId, paymentMethod, paymentExpiresAt.",
        149: "medical-service là dịch vụ quản lý dữ liệu y khoa có cấu trúc, bao gồm hồ sơ y tế, đơn thuốc, thuốc, chỉ số sức khỏe và thống kê y khoa. Một điểm đáng chú ý là dịch vụ này không hoạt động tách rời hoàn toàn với lịch hẹn mà có liên kết logic với appointment-service. Khi tạo hồ sơ y tế, dịch vụ có thể xác minh lịch hẹn tương ứng và đối chiếu thông tin bác sĩ, bệnh nhân trước khi lưu bản ghi.",
        150: "consultation-service quản lý quy trình tư vấn trực tuyến giữa bệnh nhân và bác sĩ. Vòng đời consultation gồm các trạng thái như PENDING, ACCEPTED, IN_PROGRESS, COMPLETED, đồng thời hỗ trợ REJECTED hoặc CANCELLED tùy ngữ cảnh. Dịch vụ này kết hợp REST để xử lý nghiệp vụ và WebSocket/STOMP để phát thông điệp thời gian thực tới kênh consultation.",
        151: "payment-service xử lý việc tạo đơn thanh toán, tra cứu giao dịch, tải biên lai, hủy thanh toán, xuất lịch sử thanh toán và đồng bộ callback từ MoMo sandbox. Thiết kế controller cho thấy dịch vụ vừa hỗ trợ nghiệp vụ của bệnh nhân, vừa có logic sở hữu đơn thanh toán, đồng thời liên kết lại với lịch hẹn thông qua cơ chế cập nhật thông tin payment-link.",
        152: "chatbot-service là mô-đun bổ trợ, không phải trục chính của quy trình khám chữa bệnh. Dịch vụ này đảm nhiệm việc phân loại câu hỏi, truy hồi tri thức nội bộ, tra cứu động thông tin bác sĩ hoặc phòng khám và lưu lịch sử phiên trò chuyện trong Redis. Việc đặt chatbot thành mô-đun phụ phù hợp với bản chất của hệ thống hiện tại, vì giá trị cốt lõi của nền tảng vẫn nằm ở các nghiệp vụ quản lý và đặt lịch khám.",
    }
    for idx, body_text in split_heading_bodies.items():
        body_para = insert_paragraph_after(paragraphs[idx - 1], body_text, style="Normal")
        body_para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    # Appendix: convert run-on text into readable lists.
    set_multiline_paragraph(
        paragraphs[266 - 1],
        "A.1. Thành phần giao diện người dùng quan trọng",
        [
            "frontend/src/App.jsx: router tập trung và cấu trúc điều hướng theo vai trò.",
            "frontend/src/store/authStore.js: trạng thái xác thực và vòng đời token.",
            "frontend/src/api/core/createApiClient.js: cấu hình axios, gắn JWT và refresh token.",
            "frontend/src/components/layout/Sidebar.jsx: menu theo vai trò người dùng.",
            "frontend/src/api/endpointRegistry.js: tập endpoint giao diện người dùng đang sử dụng.",
        ],
    )
    delete_paragraph(paragraphs[267 - 1])
    set_multiline_paragraph(
        paragraphs[268 - 1],
        "A.2. Thành phần backend quan trọng",
        [
            "backend/api-gateway/src/main/resources/application.yml: định tuyến gateway, CORS, circuit breaker và tuyến WebSocket.",
            "backend/user-service/src/main/java/.../AuthController.java: đăng ký, đăng nhập và làm mới token.",
            "backend/user-service/src/main/java/.../ProfileController.java: hồ sơ cá nhân và cài đặt.",
            "backend/appointment-service/src/main/java/.../AppointmentController.java: vòng đời cuộc hẹn.",
            "backend/appointment-service/src/main/java/.../entity/Appointment.java: dữ liệu cuộc hẹn và liên kết thanh toán.",
            "backend/medical-service/src/main/java/.../MedicalRecordController.java: hồ sơ y tế.",
            "backend/consultation-service/src/main/java/.../ConsultationController.java: quy trình tư vấn trực tuyến.",
            "backend/consultation-service/src/main/java/.../config/WebSocketConfig.java: cấu hình thời gian thực.",
            "backend/payment-service/src/main/java/.../PaymentController.java: thanh toán, lịch sử và biên lai.",
            "backend/chatbot-service/src/main/java/.../ChatOrchestratorService.java: pipeline điều phối chatbot.",
        ],
    )
    delete_paragraph(paragraphs[269 - 1])
    delete_paragraph(paragraphs[270 - 1])
    set_multiline_paragraph(
        paragraphs[271 - 1],
        "A.3. Hạ tầng và kiểm thử",
        [
            "backend/docker-compose.yml: hạ tầng cục bộ cho phát triển và kiểm thử.",
            "frontend/tests/e2e/README.md: nguyên tắc chạy kiểm thử đầu cuối với backend thật.",
            "frontend/src/api/contracts/gatewayCoverage.test.js: kiểm thử hợp đồng định tuyến giữa frontend và gateway.",
            "frontend/CONSULTATION_TESTS_REPORT.md: báo cáo kiểm thử đầu cuối cho mô-đun consultation.",
            "backend/docs/FULL_STACK_TEST_API_FAILURES.md: tài liệu khắc phục lỗi tích hợp.",
            "frontend/docs/FIX_503_ADMIN_ANALYTICS.md: tài liệu khắc phục lỗi analytics trên bảng điều khiển quản trị.",
        ],
    )
    delete_paragraph(paragraphs[272 - 1])
    delete_paragraph(paragraphs[273 - 1])

    # References with consistent formatting.
    references = {
        275: [
            ("[1] R. Sandhu, D. F. Ferraiolo và D. R. Kuhn, “The NIST Model for Role-Based Access Control: Towards a Unified Standard,” ", False),
            ("Proceedings of the Fifth ACM Workshop on Role-Based Access Control", True),
            (", 2000. doi: 10.1145/344287.344301.", False),
        ],
        276: [
            ("[2] P. Zhao, I. Yoo, J. Lavoie, B. J. Lavoie và E. Simoes, “Web-Based Medical Appointment Systems: A Systematic Review,” ", False),
            ("Journal of Medical Internet Research", True),
            (", vol. 19, no. 4, e134, 2017. doi: 10.2196/jmir.6747.", False),
        ],
        277: [
            ("[3] R. Chandramouli, ", False),
            ("Security Strategies for Microservices-based Application Systems", True),
            (". NIST SP 800-204, National Institute of Standards and Technology, 2019. doi: 10.6028/NIST.SP.800-204.", False),
        ],
        278: [
            ("[4] R. T. Fielding, ", False),
            ("Architectural Styles and the Design of Network-based Software Architectures", True),
            (". Doctoral dissertation, University of California, Irvine, 2000.", False),
        ],
        279: [
            ("[5] M. Jones, J. Bradley và N. Sakimura, “RFC 7519: JSON Web Token (JWT),” ", False),
            ("Internet Engineering Task Force", True),
            (", May 2015.", False),
        ],
        280: [
            ("[6] I. Fette và A. Melnikov, “RFC 6455: The WebSocket Protocol,” ", False),
            ("Internet Engineering Task Force", True),
            (", December 2011.", False),
        ],
        281: [
            ("[7] ", False),
            ("STOMP Protocol Specification", True),
            (", version 1.2, 2012. Truy cập ngày ", False),
            (TODAY_STR, False),
            (" tại: https://stomp.github.io/stomp-specification-1.2.html.", False),
        ],
        282: [
            ("[8] Z. Alhassra, S. N. Aljarah, O. A. Obeidat, M. A. Alhassan và M. A. Habahbeh, “A Review on Electronic Payments Security,” ", False),
            ("Symmetry", True),
            (", vol. 12, no. 8, 1344, 2020. doi: 10.3390/sym12081344.", False),
        ],
        283: [
            ("[9] J. Tummers, H. Tobi, C. Catal và B. Tekinerdogan, “Designing a reference architecture for health information systems,” ", False),
            ("BMC Medical Informatics and Decision Making", True),
            (", vol. 21, 210, 2021. doi: 10.1186/s12911-021-01570-2.", False),
        ],
        284: [
            ("[10] T. Shen, Y. Li và X. Chen, “A Systematic Review of Online Medical Consultation Research,” ", False),
            ("Healthcare", True),
            (", vol. 12, no. 17, 1687, 2024. doi: 10.3390/healthcare12171687.", False),
        ],
        285: [
            ("[11] R. Casanova, F. A. Villa-Garzon và J. W. Branch-Bedoya, “Architectural patterns for health information systems: a systematic review,” ", False),
            ("Frontiers in Digital Health", True),
            (", vol. 7, 1694839, 2025. doi: 10.3389/fdgth.2025.1694839.", False),
        ],
    }
    for idx, segments in references.items():
        format_reference(paragraphs[idx - 1], segments)

    normalize_fonts(doc)

    # Paragraph alignment for major headings.
    for idx in [50, 78, 104, 181, 219, 248, 265, 274]:
        paragraphs[idx - 1].alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.save(DOCX_PATH)


if __name__ == "__main__":
    main()
