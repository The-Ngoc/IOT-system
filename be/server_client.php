<?php
$url = "http://127.0.0.1:5000/predict"; 

$imagePath = "C:/Project/PBL/PBL4/img/lacay1.jpg";

if (!file_exists($imagePath)) {
    die("File không tồn tại: $imagePath");
}

// Khởi tạo cURL
$ch = curl_init();
curl_setopt($ch, CURLOPT_URL, $url);
curl_setopt($ch, CURLOPT_POST, 1);
curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);

// Gắn file vào POST (key phải 'file')
curl_setopt($ch, CURLOPT_POSTFIELDS, [
    'image' => new CURLFile($imagePath)
]);

// Thực hiện request
$response = curl_exec($ch);
curl_close($ch);

// In kết quả JSON
echo $response;
?>
