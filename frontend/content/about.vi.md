---
title: "Giới thiệu"
toc: true
---

**Vietnam AIRankings** là dự án mã nguồn mở định hướng dữ liệu (open-source, data-driven), nhằm theo dõi và thống kê các công bố khoa học của đội ngũ giảng viên tại các trường đại học ở Việt Nam tại các hội nghị quốc tế hàng đầu về trí tuệ nhân tạo.

Trong ngành khoa học máy tính, các hội nghị chuyên ngành hàng đầu (top-tier conferences) là nơi công bố những nghiên cứu mới nhất và có sức ảnh hưởng học thuật lớn nhất. Bằng việc theo dõi dữ liệu từ năm 2020 đến nay tại 13 hội nghị hàng đầu thuộc năm phân ngành (AI, Machine Learning, Computer Vision, NLP và Robotics), dự án hướng tới cung cấp một góc nhìn khách quan, minh bạch và toàn diện về năng lực nghiên cứu AI tại các trường đại học ở Việt Nam.

## Phạm vi và thu thập dữ liệu

### Hội nghị theo dõi
Dự án theo dõi 13 hội nghị hàng đầu từ năm 2020, được phân chia thành 5 lĩnh vực theo chuẩn của [CSRankings](https://csrankings.org/): **AI** (AAAI, IJCAI), **ML** (ICLR, NeurIPS, ICML), **CV** (CVPR, ICCV năm lẻ, ECCV năm chẵn), **NLP** (ACL, EMNLP) và **Rob**, tức robotics (ICRA, IROS, RSS).

Về loại hình bài báo, hệ thống chỉ thống kê các công trình chính thức dạng Long Papers tại Main Track. Những bài báo ngắn (Short papers), bài workshop, position papers, Datasets & Benchmarks track, journal track, blog posts và Tiny Papers không tính vào số liệu chính mà được thống kê riêng ở mục "Ngoài Main Track". Các bài báo thuộc phân nhánh *Findings* được xếp cùng nhóm với các bài không vào Main Track và hiển thị cùng các bài workshop. Với ICRA và IROS, hệ thống chỉ tính các bài trong kỷ yếu hội nghị, giống cách CSRankings thống kê. Các bài tạp chí được trình bày tại hai hội nghị này (ví dụ bài RA-L) không được tính.

### Đối tượng thống kê
Đối tượng được theo dõi là các giảng viên, phó giáo sư và giáo sư người Việt Nam hiện có vị trí công tác chính thức tại một trường đại học ở Việt Nam. Danh sách bao gồm cả ngạch Giảng viên, bởi chức danh Phó Giáo sư và Giáo sư tại Việt Nam do Hội đồng Giáo sư Nhà nước công nhận với quy trình đặc thù so với hệ thống tenure-track quốc tế, trong khi nhiều giảng viên trẻ hiện đã chủ trì phòng thí nghiệm và trực tiếp hướng dẫn nghiên cứu sinh tương đương vị trí Assistant hoặc Associate Professor ở nước ngoài.

Ngược lại, sinh viên, giảng viên nước ngoài cùng các nghiên cứu viên làm việc thuần túy tại doanh nghiệp hoặc viện nghiên cứu độc lập không nằm trong phạm vi thống kê của dự án. Danh sách nhân sự này được rà soát và đối chiếu thủ công, trong đó một giảng viên chỉ xuất hiện trên bảng xếp hạng sau khi đã được xác thực thông tin và có ít nhất một bài nộp được ghi nhận tại 13 hội nghị.

Công trình nghiên cứu được tính từ năm giảng viên bắt đầu công tác tại một trường đại học ở Việt Nam. Trên bản in PDF chính thức, bài báo cần ghi rõ tên trường đại học tại Việt Nam của tác giả. Trường hợp giảng viên từng công tác tại một trường đại học khác trong nước, các bài báo giai đoạn đó vẫn được ghi nhận nếu tác giả đã đảm nhiệm vị trí từ giảng viên trở lên. Ngược lại, những bài báo công bố trong thời gian làm sinh viên hoặc nghiên cứu sinh sẽ không được tính. Hệ thống cũng không ghi nhận những bài báo chỉ ghi tên doanh nghiệp hoặc viện nghiên cứu mà không có tên trường đại học đi kèm.

### Kỷ yếu chính thức và OpenReview
Dự án thu thập danh sách bài được nhận từ cổng thông tin và kỷ yếu chính thức của từng hội nghị (xem các biểu đồ bên dưới).

{{< coverage >}}

Điểm rỗng (†) đánh dấu năm mà danh sách chính thức của hội nghị không in đơn vị công tác, do đó đơn vị của tác giả được đối chiếu thủ công từ trang đầu bản in PDF. Những bài chưa thể xác định đầy đủ đơn vị của từng tác giả sẽ tạm thời chưa đưa vào các chỉ số phân tích hợp tác.
‡ Danh sách sơ bộ do hội nghị công bố trước ngày diễn ra chính thức và đang tiếp tục được cập nhật.

### Đối chiếu tác giả và bài báo chưa chính thức
Đối với dữ liệu OpenReview, các bài báo được khớp chính xác thông qua Profile ID cá nhân. Đối với kỷ yếu hội nghị, hệ thống đối chiếu theo tên tác giả và tự động ghi nhận nếu đơn vị công tác in trên bài trùng khớp với trường đại học của giảng viên. Trong trường hợp bài báo ghi nhận một cơ quan khác tại Việt Nam hoặc danh sách hội nghị thiếu thông tin đơn vị (`†`), chúng tôi sẽ kiểm tra thủ công từng bản PDF. Nếu bài báo chỉ ghi đơn vị ở nước ngoài, tác giả được xác định là người khác trùng tên.

Khi danh sách chính thức từ hội nghị chưa được phát hành đầy đủ{{< provisional >}}, những công trình được công bố trên trang cá nhân hoặc trang của phòng lab sẽ được ghi nhận tạm thời dưới dạng `+N` kèm nhãn "chưa chính thức" cho đến khi kỷ yếu và dữ liệu OpenReview xuất bản hoàn tất.

## Phương pháp tính điểm

### Điểm giảng viên
Mỗi bài báo được nhận có tổng điểm là 1,0, chia đều cho số tác giả của bài (`1 / N`). Điểm của giảng viên là tổng điểm phân đoạn từ các bài báo hợp lệ theo mô hình của [CSRankings](https://csrankings.org/).

### Điểm trường
Điểm của các giảng viên thuộc trường được cộng riêng theo từng lĩnh vực (AI, ML, CV, NLP, Rob). Điểm chung cuộc của trường là trung bình nhân (geometric mean) của `(Điểm lĩnh vực + 1)` trên cả 5 lĩnh vực (căn bậc 5 của tích). Việc cộng 1 giúp một lĩnh vực chưa có bài không kéo tổng điểm về 0, đồng thời khuyến khích sự phát triển đồng đều giữa các phân ngành.

### Vai trò tác giả và hướng dẫn sinh viên
Trang thông tin của từng trường và giảng viên cung cấp thêm hai biểu đồ lọc riêng các bài báo mà trường hoặc giảng viên giữ vị trí **tác giả đầu (first author)** hoặc chiếm **đa số (>50%) số tác giả**. Đối với các bạn sinh viên và nghiên cứu sinh đang tìm kiếm giáo sư hướng dẫn (advisor), đây là một chỉ dấu rất đáng quan tâm: tỷ lệ bài báo có tác giả đầu hoặc đa số tác giả cùng trường cao thường phản ánh giảng viên dành nhiều thời gian làm việc và trực tiếp hướng dẫn sinh viên trong phòng lab của mình. Ngược lại, nếu tỷ lệ này thấp, điều đó thường cho thấy giảng viên dành nhiều thời gian hơn cho các dự án hợp tác đối ngoại với các nhóm nghiên cứu bên ngoài.

## Dữ liệu bài nộp và ước tính tỷ lệ

### Mức độ công khai dữ liệu phản biện
Chính sách công khai dữ liệu phản biện giữa các hội nghị có sự khác biệt lớn:

| Hội nghị | Bài được nhận | Bài bị từ chối và tự rút |
|:---|:---|:---|
| **ICLR** | Công khai | Công khai toàn bộ bài nộp |
| **NeurIPS** | Công khai | Chỉ công khai khi tác giả tự nguyện chia sẻ |
| **ACL, EMNLP, CVPR** | Công khai | Không công khai (ngoại trừ các bài xuất bản ở Findings track) |
| **ICML, ICCV, ECCV, AAAI, IJCAI, ICRA, IROS, RSS** | Công khai | Hoàn toàn bảo mật |

Các hội nghị như ACL, EMNLP hay CVPR không công khai bài bị từ chối, nhưng các bài được công bố ở Findings track cho biết bài đó không được nhận vào Main Track (dù vẫn không thể biết được toàn bộ các bài bị từ chối khác). Do đó, vì chỉ riêng ICLR công khai đầy đủ số liệu bài nộp và bài bị từ chối, một giảng viên nộp bài thường xuyên tại ICLR sẽ có số lượng bài bị từ chối hiển thị nhiều hơn so với người không nộp ICLR. Trên hệ thống, số bài **Bị từ chối** có ghi nhận bao gồm các bài bị từ chối sau phản biện, bài tác giả tự rút, bài bị loại sơ bộ (desk-rejected) và bài chuyển sang Findings. Số bài **Đã nộp** được tính bằng tổng số bài được nhận và số bài bị từ chối được ghi nhận.

### Ước tính bài nộp tại các hội nghị bảo mật thông tin
Để biểu đồ theo năm trên trang cá nhân phản ánh cân bằng hơn, hệ thống ước tính số bài không được nhận ở các hội nghị bảo mật thông tin dựa trên chính lịch sử nộp bài ICLR của giảng viên đó thông qua kỹ thuật làm mịn Laplace:

{{< ratio-eq >}}

Chẳng hạn, với 9 bài nộp ICLR và 1 bài được nhận, tỷ lệ là `(9 + 1) / (1 + 1) = 5`, tức mỗi bài được nhận ở hội nghị khác được ước tính tương ứng với 5 lượt nộp (mặc định bằng 1 nếu giảng viên chưa từng nộp ICLR). Việc cộng 1 giúp mẫu số luôn khác 0 và giữ ước lượng ổn định khi số bài còn ít. Đây là phép ước tính thống kê theo lượt nộp: một bài bị từ chối ở hội nghị này rồi được nhận ở hội nghị sau được tính là hai lượt thử.

Đáng chú ý, phép ước tính này chỉ áp dụng cho những hội nghị chắc chắn có bài nộp dựa trên minh chứng là có ít nhất một bài được nhận. Chẳng hạn, nếu một giảng viên có 1 bài được nhận tại AAAI và có lịch sử nộp bài tại ICLR, hệ thống mới ngoại suy số lượt nộp tại AAAI. Nếu giảng viên không có bài nào được nhận tại AAAI, hệ thống hoàn toàn không ước tính lượt nộp nào cho hội nghị đó vì không có căn cứ xác định họ có nộp bài hay không.

## Hướng nghiên cứu

Trang [Hướng nghiên cứu](../research/) giúp giải đáp câu hỏi mà các con số xếp hạng đơn thuần không thể hiện được: *mỗi thầy cô thực sự đang giải quyết những bài toán nào, và đâu là những câu hỏi mở tiếp theo trong hướng đi đó?* Trang được thiết kế dành cho các bạn sinh viên, học viên cao học, ứng viên nghiên cứu sinh cũng như những người làm nghiên cứu ở các lĩnh vực liên quan. Nội dung hoàn toàn được tổng hợp từ nguồn tài liệu công khai: các bài báo được theo dõi trên hệ thống (cả bài được nhận và bài nộp), tóm tắt và phần giới hạn do chính tác giả nêu trong bài, cùng các nhận xét phản biện mở trên OpenReview.

### Trang cho thấy gì

- **Danh mục chủ đề chung:** Hệ thống quy tụ 19 chủ đề nghiên cứu bao quát các hội nghị được theo dõi. Khi chọn một chủ đề, bạn có thể xem ngay danh sách các thầy cô tại Việt Nam có công bố trong hướng đó, được sắp xếp theo [điểm CSRankings](#phương-pháp-tính-điểm) của chủ đề (chỉ tính bài được nhận).
- **Trang chuyên biệt cho từng thầy cô:** Mỗi trang mở đầu bằng phần tổng quan và tóm tắt các thách thức còn mở, sau đó phân tích chi tiết theo từng chủ đề. Mỗi chủ đề bao gồm bài toán đặt ra, ý tưởng tiếp cận cốt lõi, kết quả đạt được, những câu hỏi mở (gồm hạn chế do tác giả chỉ ra và trích dẫn nhận xét phản biện công khai), cùng liên kết đến văn bản bài báo, nguồn phát hành chính thức và OpenReview.
- **Biểu đồ phát triển hướng nghiên cứu:** Sơ đồ trực quan thể hiện các bài báo theo chủ đề và từng năm. Các đường cong nối một bài báo với công trình trước đó của cùng thầy cô mà bài này trích dẫn, giúp bạn hình dung mạch phát triển liên tục của một hướng nghiên cứu theo thời gian.

### Trang giúp ích thế nào

- **Tìm người hướng dẫn nghiên cứu:** Bảng tổng hợp theo chủ đề và điểm số cho thấy rõ các công bố gần đây của thầy cô tập trung vào lĩnh vực nào—điều mà tên tuổi hay trường công tác đơn thuần không phản ánh hết. Một thầy cô có nhiều bài báo gần đây trong đúng chủ đề bạn quan tâm sẽ là lựa chọn phù hợp hơn so với một tên tuổi lớn nhưng làm ở phân ngành khác. Danh sách bài báo dưới mỗi chủ đề cũng là tài liệu đọc lý tưởng trước khi bạn liên hệ với thầy cô.
- **Lựa chọn đề tài nghiên cứu:** Mỗi câu hỏi mở đánh dấu một điểm mà tác giả hoặc phản biện nhận định là chưa được giải quyết trọn vẹn—chẳng hạn như một kịch bản thực nghiệm chưa thử nghiệm, chi phí tính toán phát sinh, hay một mô hình đối chứng (baseline) mà phản biện yêu cầu. Đối với sinh viên, đây là điểm xuất phát cụ thể để tham gia nghiên cứu cùng thầy cô: bắt đầu từ một câu hỏi mở, đọc kỹ bài báo liên quan và đề xuất một phần việc rõ ràng, vừa sức.
- **Liên hệ với thầy cô hiệu quả hơn:** Việc nhắc đến một bài báo cụ thể và thảo luận về câu hỏi mở của công trình sẽ cho thấy bạn đã thực sự tìm hiểu và đọc bài nghiêm túc trước khi gửi email xin hướng dẫn.

### Giới hạn

Các trang nội dung này mang tính tóm tắt tổng hợp chứ không phải đánh giá định tính. Hệ thống không đưa ra điểm số đánh giá bài báo hay nhận xét chủ quan về việc một hướng nghiên cứu có đáng theo đuổi hay không. Với những bài báo không tiếp cận được toàn văn hoặc không có nhận xét phản biện mở (như ở AAAI hay ICRA), nội dung chỉ dựa trên phần tóm tắt (abstract). Các nhà nghiên cứu và thầy cô trong từng chuyên ngành luôn hiểu rõ xu hướng phát triển cũng như bài toán nào thực sự có tác động lớn, do đó có thể có góc nhìn đa chiều hơn. Bạn nên xem các tóm tắt này như một điểm tham khảo khởi đầu hữu ích và hãy trao đổi trực tiếp với thầy cô và nhóm nghiên cứu để có định hướng tốt nhất.

## Thông tin dự án và lời cảm ơn

Dự án này do **Lê Thành** ([thanhle.xyz](http://thanhle.xyz)) lên ý tưởng, thiết kế và quản lý nội dung, được xây dựng với sự trợ giúp của [Claude](https://www.anthropic.com/claude) và biên tập, hoàn thiện văn phong với sự hỗ trợ của [Gemini](https://gemini.google.com/). Tôi thực hiện trang web này từ sự tò mò cá nhân, với hy vọng đóng góp một nguồn tham khảo minh bạch, hữu ích cho cộng đồng học thuật và những ai quan tâm đến nghiên cứu AI tại Việt Nam.

Toàn bộ mã nguồn và dữ liệu được công khai tại [GitHub](https://github.com/thanhlexyz/vn-at-top-ai-conference). Nếu thấy trang hữu ích, bạn có thể tặng dự án một ngôi sao ⭐ trên GitHub, hoặc gửi thông tin bổ sung, đính chính qua trang [Góp ý](../feedback/). Lượt truy cập được thống kê bằng [GoatCounter](https://www.goatcounter.com/) (không dùng cookie và không lưu dữ liệu cá nhân).

**Lời cảm ơn:**
- **TS. [Võ Sỹ Nam](https://vingen.vinbigdata.org/teams/vo-sy-nam/):** Đã góp ý và gợi ý xem riêng số liệu gần đây để thấy rõ bước chuyển của nghiên cứu AI, nay là chế độ **Năm qua** mà các bảng và đồ thị hiển thị đầu tiên, bắt đầu từ [trang chủ](../).
- **GS. [Huỳnh Thị Thanh Bình](../professors/huynh-thi-thanh-binh/):** Đã góp ý mở rộng theo dõi thêm EMNLP, ICCV, ECCV, AAAI, IJCAI và phân nhóm theo chuẩn CSRankings.
- **GS. [ThanhVu Nguyen](https://tvn.roars.dev/):** Tác giả của bộ công cụ đã truyền cảm hứng cho dự án này:
  - [CS Picks](https://cspicks.roars.dev/) — so sánh giảng viên và trường đại học ngành Khoa học Máy tính tại Mỹ theo hướng nghiên cứu và tài trợ NSF.
  - [CS Conferences](https://cspicks.roars.dev/csconfs.html) — tra cứu thời gian và hạn nộp bài của các hội nghị khoa học máy tính.
  - [VietProfs](https://vietprofs.roars.dev/) — danh bạ giáo sư và giảng viên người Việt trên toàn thế giới.
